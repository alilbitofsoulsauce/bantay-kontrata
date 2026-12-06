use serde::{Deserialize, Deserializer, Serialize};
use serde::de::{self, MapAccess, Visitor};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    env, fmt, fs,
    fs::File,
    io::{self, Read},
    path::{Path, PathBuf},
    process::ExitCode,
};

const MAX_METADATA: u64 = 8 * 1024 * 1024;
const MAX_FILES: usize = 4096;
const MAX_DEPTH: usize = 12;
const RELEASE_SCHEMA: &str = "bantay-kontrata-release-v1";
const CASE_SCHEMA: &str = "bantay-kontrata-case-index-v1";
type Res<T> = Result<T, Box<dyn std::error::Error>>;

fn distinct<'de, D: Deserializer<'de>>(deserializer: D) -> Result<BTreeMap<String, String>, D::Error> {
    struct Distinct;
    impl<'de> Visitor<'de> for Distinct {
        type Value = BTreeMap<String, String>;
        fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
            f.write_str("an object mapping distinct strings to strings")
        }
        fn visit_map<A: MapAccess<'de>>(self, mut access: A) -> Result<Self::Value, A::Error> {
            let mut result = BTreeMap::new();
            while let Some((key, value)) = access.next_entry::<String, String>()? {
                if result.insert(key, value).is_some() {
                    return Err(de::Error::custom("duplicate map key"));
                }
            }
            Ok(result)
        }
    }
    deserializer.deserialize_map(Distinct)
}

#[derive(Deserialize)]
struct Manifest {
    schema: String,
    snapshot_id: String,
    model_input_id: String,
    #[serde(deserialize_with = "distinct")]
    files: BTreeMap<String, String>,
}

#[derive(Deserialize)]
struct Index {
    schema: String,
    #[serde(deserialize_with = "distinct")]
    cases: BTreeMap<String, String>,
}

#[derive(Serialize)]
struct Verified {
    release_id: String,
    snapshot_id: String,
    model_input_id: String,
    files_verified: usize,
}

#[derive(Serialize)]
struct Diff<'a> {
    left_release: &'a str,
    right_release: &'a str,
    added: Vec<&'a str>,
    changed: Vec<&'a str>,
    missing_from_right: Vec<&'a str>,
    unchanged_count: usize,
}

fn is_digest(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn safe_component(component: &str) -> bool {
    if component.is_empty() || component == "." || component == ".." || component.ends_with('.') ||
        !component.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.')) {
        return false;
    }
    let stem = component.split('.').next().unwrap_or_default().to_ascii_uppercase();
    !matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL") &&
        !(stem.len() == 4 && (stem.starts_with("COM") || stem.starts_with("LPT")) &&
          matches!(stem.as_bytes()[3], b'0'..=b'9'))
}

fn safe_relative(name: &str) -> bool {
    name.len() <= 240 && name.split('/').count() <= MAX_DEPTH &&
        name.split('/').all(safe_component)
}

fn is_link(meta: &fs::Metadata) -> bool {
    #[cfg(windows)]
    {
        use std::os::windows::fs::MetadataExt;
        if meta.file_attributes() & 0x400 != 0 { return true; }
    }
    meta.file_type().is_symlink()
}

fn checked_path(root: &Path, relative: &str) -> Res<PathBuf> {
    if !safe_relative(relative) { return Err(format!("unsafe bundle path: {relative:?}").into()); }
    let mut current = root.to_owned();
    let mut parts = relative.split('/').peekable();
    while let Some(part) = parts.next() {
        current.push(part);
        let meta = fs::symlink_metadata(&current).map_err(|e| format!("{relative}: {e}"))?;
        if is_link(&meta) || (parts.peek().is_some() && !meta.is_dir())
            || (parts.peek().is_none() && !meta.is_file()) {
            return Err(format!("{relative}: expected a regular contained file, no links").into());
        }
    }
    Ok(current)
}

fn small_file(path: &Path) -> Res<Vec<u8>> {
    let mut bytes = Vec::new();
    File::open(path)?.take(MAX_METADATA + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > MAX_METADATA {
        return Err("manifest or case index exceeds 8 MiB".into());
    }
    Ok(bytes)
}

fn hash_file(path: &Path) -> Res<String> {
    let mut digest = Sha256::new();
    io::copy(&mut File::open(path)?, &mut digest)?;
    Ok(format!("{:x}", digest.finalize()))
}

fn inventory(directory: &Path, prefix: &str, files: &mut BTreeSet<String>, depth: usize) -> Res<()> {
    if depth >= MAX_DEPTH { return Err("bundle exceeds directory depth limit".into()); }
    for entry in fs::read_dir(directory)? {
        let entry = entry?;
        let leaf = entry.file_name();
        let leaf = leaf.to_str().ok_or("non-UTF-8 bundle entry name")?;
        if !safe_component(leaf) { return Err(format!("unsafe bundle entry: {leaf:?}").into()); }
        let name = if prefix.is_empty() { leaf.to_owned() } else { format!("{prefix}/{leaf}") };
        let meta = fs::symlink_metadata(entry.path())?;
        if is_link(&meta) { return Err(format!("{name}: linked bundle entry").into()); }
        if meta.is_dir() {
            inventory(&entry.path(), &name, files, depth + 1)?;
        } else if meta.is_file() {
            files.insert(name);
            if files.len() > MAX_FILES + 1 { return Err("bundle exceeds file count limit".into()); }
        } else {
            return Err(format!("{name}: unsupported bundle entry").into());
        }
    }
    Ok(())
}

fn verified(root: &Path) -> Res<(Verified, Manifest)> {
    let base = fs::symlink_metadata(root)?;
    if is_link(&base) || !base.is_dir() { return Err("expected a regular release directory".into()); }
    let raw = small_file(&checked_path(root, "manifest.json")?)?;
    let release_id = format!("{:x}", Sha256::digest(&raw));
    // A copied bundle may have a friendly folder name; a content-addressed
    // edition folder, if present, must agree with the bytes inside it.
    if let Some(name) = root.file_name().and_then(|n| n.to_str()) {
        if is_digest(name) && name != release_id { return Err("edition folder does not match manifest digest".into()); }
    }
    let manifest: Manifest = serde_json::from_slice(&raw)?;
    if manifest.schema != RELEASE_SCHEMA || !is_digest(&manifest.snapshot_id)
        || !is_digest(&manifest.model_input_id) || manifest.files.len() > MAX_FILES
        || manifest.files.get("model-inputs.json") != Some(&manifest.model_input_id)
        || !manifest.files.contains_key("dashboard/Bantay_Kontrata_Dashboard.html")
        || !manifest.files.contains_key("dashboard/validation.json") {
        return Err("unsupported or incomplete release manifest".into());
    }
    let mut lower = BTreeSet::new();
    for (name, expected) in &manifest.files {
        if name.eq_ignore_ascii_case("manifest.json") || !is_digest(expected)
            || !lower.insert(name.to_ascii_lowercase()) {
            return Err(format!("invalid or colliding manifest entry: {name:?}").into());
        }
        let actual = hash_file(&checked_path(root, name)?)?;
        if actual != *expected { return Err(format!("{name}: SHA-256 mismatch").into()); }
    }
    let mut disk = BTreeSet::new();
    inventory(root, "", &mut disk, 0)?;
    disk.remove("manifest.json");
    if !disk.iter().eq(manifest.files.keys()) {
        return Err("release lists a different set of files than it contains".into());
    }
    Ok((Verified { release_id, snapshot_id: manifest.snapshot_id.clone(),
        model_input_id: manifest.model_input_id.clone(), files_verified: manifest.files.len() }, manifest))
}

fn read_index(root: &Path, manifest: &Manifest) -> Res<Index> {
    let name = "case-index.json";
    let expected = manifest.files.get(name).ok_or("release does not contain a verified case index")?;
    let content = small_file(&checked_path(root, name)?)?;
    if format!("{:x}", Sha256::digest(&content)) != *expected {
        return Err("case-index.json: SHA-256 mismatch".into());
    }
    let result: Index = serde_json::from_slice(&content)?;
    if result.schema != CASE_SCHEMA || result.cases.iter().any(|(key, digest)|
        key.is_empty() || key.len() > 250 || key.chars().any(char::is_control) || !is_digest(digest)) {
        return Err("unsupported or invalid case index".into());
    }
    Ok(result)
}

fn compare<'a>(left_id: &'a str, right_id: &'a str, left: &'a Index, right: &'a Index) -> Diff<'a> {
    let mut report = Diff { left_release: left_id, right_release: right_id, added: vec![],
        changed: vec![], missing_from_right: vec![], unchanged_count: 0 };
    for (key, digest) in &right.cases {
        match left.cases.get(key) {
            None => report.added.push(key),
            Some(old) if old != digest => report.changed.push(key),
            _ => report.unchanged_count += 1,
        }
    }
    report.missing_from_right.extend(left.cases.keys().filter(|key| !right.cases.contains_key(*key)).map(String::as_str));
    report
}

fn run() -> Res<()> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    let value = match args.as_slice() {
        [operation, release] if operation == "verify" => serde_json::to_value(verified(Path::new(release))?.0)?,
        [operation, left, right] if operation == "diff" => {
            let left = Path::new(left);
            let right = Path::new(right);
            let (lv, lm) = verified(left)?;
            let (rv, rm) = verified(right)?;
            serde_json::to_value(compare(&lv.release_id, &rv.release_id, &read_index(left, &lm)?, &read_index(right, &rm)?))?
        }
        _ => return Err("usage: bantay verify <release-directory> | bantay diff <left-release> <right-release>".into()),
    };
    println!("{}", serde_json::to_string_pretty(&value)?);
    Ok(())
}

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => { eprintln!("bantay: {error}"); ExitCode::FAILURE }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::time::{SystemTime, UNIX_EPOCH};

    struct Temp(PathBuf);
    impl Temp {
        fn new() -> Self {
            let nanos = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
            let path = env::temp_dir().join(format!("bantay-cli-{}-{nanos}", std::process::id()));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Temp { fn drop(&mut self) { let _ = fs::remove_dir_all(&self.0); } }

    fn make_fixture(path: &Path) {
        fs::create_dir(path.join("dashboard")).unwrap();
        let index = json!({"schema": CASE_SCHEMA, "cases": {"tender:1": "1".repeat(64)}});
        let values = [
            ("model-inputs.json", "{}".to_owned()),
            ("case-index.json", index.to_string()),
            ("dashboard/validation.json", "{}".to_owned()),
            ("dashboard/Bantay_Kontrata_Dashboard.html", "<h1>Test only</h1>".to_owned()),
        ];
        let mut files = BTreeMap::new();
        for (name, content) in values {
            fs::write(path.join(name), content).unwrap();
            files.insert(name, hash_file(&path.join(name)).unwrap());
        }
        let manifest = json!({"schema": RELEASE_SCHEMA, "snapshot_id": "0".repeat(64),
            "model_input_id": files["model-inputs.json"], "files": files});
        fs::write(path.join("manifest.json"), manifest.to_string()).unwrap();
    }

    #[test]
    fn verifies_then_detects_one_byte_change() {
        let t = Temp::new();
        make_fixture(&t.0);
        assert_eq!(verified(&t.0).unwrap().0.files_verified, 4);
        let p = t.0.join("dashboard/Bantay_Kontrata_Dashboard.html");
        let mut raw = fs::read(&p).unwrap();
        raw[4] ^= 1;
        fs::write(p, raw).unwrap();
        assert!(verified(&t.0).err().unwrap().to_string().contains("SHA-256 mismatch"));
    }

    #[test]
    fn refuses_unlisted_files() {
        let t = Temp::new();
        make_fixture(&t.0);
        fs::write(t.0.join("extra.txt"), "unlisted").unwrap();
        assert!(verified(&t.0).err().unwrap().to_string().contains("different set of files"));
    }

    #[test]
    fn rejects_ambiguous_paths_and_duplicate_keys() {
        for name in ["../outside", "data/a/../../b", "C:/a", "a\\b", "a//b", "CON.txt", "a.", "a:ads"] {
            assert!(!safe_relative(name), "{name}");
        }
        assert!(safe_relative("data/official/ted-1.csv"));
        assert!(serde_json::from_str::<Index>(r#"{"schema":"x","cases":{"x":"a","x":"b"}}"#).is_err());
    }

    #[test]
    fn reports_alphabetically_and_does_not_infer_retirement() {
        let left = Index { schema: CASE_SCHEMA.into(), cases: [("b","x"),("c","b"),("a","a")].into_iter()
            .map(|(k,v)| (k.into(),v.into())).collect() };
        let right = Index { schema: CASE_SCHEMA.into(), cases: [("d","x"),("e","b"),("b","y"),("a","a")].into_iter()
            .map(|(k,v)| (k.into(),v.into())).collect() };
        let result = compare("old", "new", &left, &right);
        assert_eq!(result.added, ["d", "e"]);
        assert_eq!(result.changed, ["b"]);
        assert_eq!(result.missing_from_right, ["c"]);
        assert_eq!(result.unchanged_count, 1);
    }
}
