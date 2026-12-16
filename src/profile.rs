use std::{
    collections::{HashMap, HashSet},
    fs,
    io::{self, Write},
    path::{Path, PathBuf},
    time::SystemTime,
};
use tempfile::NamedTempFile;

pub type Result<T> = std::result::Result<T, String>;
pub const SEP: &str = "_separator";
pub const META: &str =
    "[General]\nmodid=0\nversion=\nnewestVersion=\ncategory=0\ninstallationFile=\n";
pub struct Profile {
    pub path: PathBuf,
    pub mods: PathBuf,
    pub order: Vec<String>,
    pub flags: HashMap<String, char>,
    original: String,
}
pub fn atomic(path: &Path, data: &[u8]) -> io::Result<()> {
    let mut tmp = NamedTempFile::new_in(path.parent().unwrap())?;
    tmp.write_all(data)?;
    tmp.as_file().sync_all()?;
    tmp.persist(path)?;
    Ok(())
}
pub fn separator(s: &str) -> bool {
    let Some(name) = s.strip_suffix(SEP) else {
        return false;
    };
    let stem = s.split('.').next().unwrap().trim_end().to_ascii_uppercase();
    !name.trim().is_empty()
        && name.trim() == name
        && !name.starts_with('.')
        && s.len() <= 150
        && !s
            .chars()
            .any(|c| c.is_control() || "<>:\"/\\|?*".contains(c))
        && !matches!(
            stem.as_str(),
            "CON" | "PRN" | "AUX" | "NUL" | "CONIN$" | "CONOUT$"
        )
        && !((stem.starts_with("COM") || stem.starts_with("LPT"))
            && stem.chars().count() == 4
            && "0123456789¹²³".contains(stem.chars().last().unwrap()))
}
fn entry(line: &str) -> bool {
    line.starts_with(['+', '-', '*'])
}
fn parse(raw: &str) -> Result<(Vec<String>, HashMap<String, char>)> {
    let mut order = vec![];
    let mut flags = HashMap::new();
    let mut seen = HashSet::new();
    for l in raw
        .trim_start_matches('\u{feff}')
        .lines()
        .filter(|s| entry(s))
    {
        let n = &l[1..];
        if n.trim().is_empty()
            || n.chars().any(|c| c.is_control() || "/\\".contains(c))
            || !seen.insert(n.to_lowercase())
        {
            return Err(format!("Invalid or duplicate profile entry: {n}"));
        }
        order.push(n.to_owned());
        flags.insert(n.to_owned(), l.chars().next().unwrap());
    }
    if order.is_empty() {
        return Err("No mod entries found in this profile.".into());
    }
    order.reverse();
    Ok((order, flags))
}
fn err(e: io::Error) -> String {
    e.to_string()
}
impl Profile {
    pub fn open(path: PathBuf, mods: PathBuf) -> Result<Self> {
        if path.file_name().is_none_or(|n| n != "modlist.txt")
            || !mods.is_dir()
            || !fs::symlink_metadata(&path).map_err(err)?.is_file()
        {
            return Err("Select a regular modlist.txt and its existing mods directory.".into());
        }
        let original = fs::read_to_string(&path).map_err(err)?;
        let (order, flags) = parse(&original)?;
        Ok(Self {
            path,
            mods,
            original,
            order,
            flags,
        })
    }
    pub fn backup(&self) -> PathBuf {
        self.path.with_file_name("modlist.txt.ai_backup")
    }
    pub fn protected(&self, n: &str) -> bool {
        self.flags.get(n) == Some(&'*')
    }
    pub fn validate(&self, next: &[String], locks: &HashSet<String>) -> Result<()> {
        let mut seen = HashSet::new();
        let mut unique = HashSet::new();
        for n in next {
            if !seen.insert(n) || !unique.insert(n.to_lowercase()) {
                return Err(format!("Duplicate entry: {n}"));
            }
            if !self.flags.contains_key(n) && !separator(n) {
                return Err(format!("Unknown mod or invalid separator: {n}"));
            }
        }
        for (i, n) in self.order.iter().enumerate() {
            if !seen.contains(n) && !n.ends_with(SEP) {
                return Err(format!("Missing mod: {n}"));
            }
            if (self.protected(n) || locks.contains(n)) && next.get(i) != Some(n) {
                return Err(format!("Locked position changed: {n}"));
            }
        }
        Ok(())
    }
    fn render(&self, next: &[String]) -> String {
        let mut it = next
            .iter()
            .rev()
            .map(|n| format!("{}{n}", self.flags.get(n).unwrap_or(&'-')));
        let mut lines = Vec::new();
        for l in self.original.trim_start_matches('\u{feff}').lines() {
            if entry(l) {
                if let Some(row) = it.next() {
                    lines.push(row)
                }
            } else {
                lines.push(l.to_string())
            }
        }
        lines.extend(it);
        let nl = if self.original.contains("\r\n") {
            "\r\n"
        } else {
            "\n"
        };
        let mut out = lines.join(nl);
        if self.original.ends_with('\n') {
            out.push_str(nl)
        }
        if self.original.starts_with('\u{feff}') {
            out.insert(0, '\u{feff}')
        }
        out
    }
    fn unchanged(&self) -> Result<()> {
        if fs::read(&self.path).map_err(err)? != self.original.as_bytes() {
            return Err("Profile changed on disk. Reopen the sorter before writing.".into());
        }
        Ok(())
    }
    pub fn commit(&mut self, proposal: Option<&[String]>, locks: &HashSet<String>) -> Result<()> {
        self.unchanged()?;
        let text = match proposal {
            Some(next) => {
                self.validate(next, locks)?;
                self.render(next)
            }
            None => fs::read_to_string(self.backup()).map_err(err)?,
        };
        let (order, flags) = parse(&text)?;
        if proposal.is_none() {
            for (n, f) in &self.flags {
                if !n.ends_with(SEP) && flags.get(n).is_none_or(|g| (*f == '*') != (*g == '*')) {
                    return Err("Backup belongs to a different mod list.".into());
                }
            }
            for n in &order {
                if !self.flags.contains_key(n) && !separator(n) {
                    return Err("Backup contains mods outside this profile.".into());
                }
            }
        }
        let stamp = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let path = self.path.with_file_name(format!("modlist.txt.bak_{stamp}"));
        let mut backup = fs::File::create_new(path).map_err(err)?;
        backup.write_all(self.original.as_bytes()).map_err(err)?;
        backup.sync_all().map_err(err)?;
        let mut made = vec![];
        let result = (|| -> Result<()> {
            for n in order.iter().filter(|n| !self.flags.contains_key(*n)) {
                if !separator(n) {
                    return Err("Invalid separator.".into());
                }
                let dir = self.mods.join(n);
                if let Ok(md) = fs::symlink_metadata(&dir) {
                    if proposal.is_some() || !md.is_dir() {
                        return Err(format!(
                            "A folder already exists for {n}. Choose a different name."
                        ));
                    }
                    continue;
                }
                fs::create_dir(&dir).map_err(err)?;
                made.push(dir.clone());
                let mut meta = fs::File::create_new(dir.join("meta.ini")).map_err(err)?;
                meta.write_all(META.as_bytes()).map_err(err)?;
            }
            self.unchanged()?;
            if proposal.is_some() {
                atomic(&self.backup(), self.original.as_bytes()).map_err(err)?
            }
            self.unchanged()?;
            atomic(&self.path, text.as_bytes()).map_err(err)
        })();
        if let Err(e) = result {
            for dir in made {
                if fs::symlink_metadata(&dir).is_ok_and(|m| m.is_dir()) {
                    let p = dir.join("meta.ini");
                    if fs::read_to_string(&p).is_ok_and(|s| s == META) {
                        let _ = fs::remove_file(p);
                    }
                    let _ = fs::remove_dir(dir);
                }
            }
            return Err(e);
        }
        self.original = text;
        self.order = order;
        self.flags = flags;
        Ok(())
    }
}

pub fn moved(before: &[String], after: &[String]) -> HashSet<String> {
    let positions: HashMap<_, _> = before.iter().enumerate().map(|(i, n)| (n, i)).collect();
    let mut tails: Vec<(usize, usize)> = vec![];
    let mut prev = vec![None; after.len()];
    let mut changed: HashSet<_> = after.iter().cloned().collect();
    for (i, n) in after.iter().enumerate() {
        let Some(&v) = positions.get(n) else { continue };
        let j = tails.partition_point(|(p, _)| *p < v);
        if j > 0 {
            prev[i] = Some(tails[j - 1].1)
        }
        if j == tails.len() {
            tails.push((v, i))
        } else {
            tails[j] = (v, i)
        }
    }
    let mut k = tails.last().map(|t| t.1);
    while let Some(i) = k {
        changed.remove(&after[i]);
        k = prev[i]
    }
    changed
}
