use super::*;
use std::io::{BufRead, BufReader, Read, Write};

fn sample(raw: &str) -> (tempfile::TempDir, Profile) {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("modlist.txt");
    fs::write(&path, raw).unwrap();
    let p = Profile::open(path, dir.path().into()).unwrap();
    (dir, p)
}
fn names(v: &[&str]) -> Vec<String> {
    v.iter().map(|n| n.to_string()).collect()
}
#[test]
fn roundtrip() {
    let raw = "\u{feff}# notes\r\n+Небо\r\n-Clouds\r\n*DLC\r\n";
    let (_d, mut p) = sample(raw);
    let mut v = p.order.clone();
    assert_eq!(v, names(&["DLC", "Clouds", "Небо"]));
    v.swap(1, 2);
    p.commit(Some(&v), &HashSet::new()).unwrap();
    assert_eq!(
        fs::read_to_string(&p.path).unwrap(),
        "\u{feff}# notes\r\n-Clouds\r\n+Небо\r\n*DLC\r\n"
    );
    p.commit(None, &HashSet::new()).unwrap();
    assert_eq!(fs::read_to_string(&p.path).unwrap(), raw)
}
#[test]
fn stale() {
    let (_d, mut p) = sample("+A\n+B");
    fs::write(&p.path, "+C").unwrap();
    assert!(
        p.commit(Some(&names(&["A", "B"])), &HashSet::new())
            .is_err()
    );
    assert_eq!(fs::read_to_string(&p.path).unwrap(), "+C");
    assert!(!p.backup().exists())
}
#[test]
fn invalid_orders() {
    let (_d, p) = sample("+A\n+B\n*DLC");
    for v in [
        vec!["DLC", "A"],
        vec!["DLC", "A", "B", "B"],
        vec!["DLC", "B", "A", "X"],
        vec!["A", "B", "DLC"],
        vec!["DLC", "B", "A", "../x_separator"],
    ] {
        assert!(p.validate(&names(&v), &HashSet::new()).is_err())
    }
    assert!(
        p.validate(&names(&["DLC", "A", "B"]), &HashSet::from(["B".into()]))
            .is_err()
    );
}
#[test]
fn invalid_names() {
    for s in [
        "../x_separator",
        "COM1.txt_separator",
        ":x_separator",
        "A\\B_separator",
        "_separator",
        ".x_separator",
        "x\n_separator",
        "LPT².xyz_separator",
    ] {
        assert!(!profile::separator(s), "{s}")
    }
}
#[test]
fn separators() {
    let (_d, mut p) = sample("+A\n-B");
    let next = names(&["Models_separator", "B", "A"]);
    p.commit(Some(&next), &HashSet::new()).unwrap();
    assert_eq!(
        fs::read_to_string(p.mods.join("Models_separator/meta.ini")).unwrap(),
        profile::META
    );
    assert_eq!(
        fs::read_to_string(&p.path).unwrap(),
        "+A\n-B\n-Models_separator"
    )
}
#[test]
fn failed_folder_rolls_back() {
    let (_d, mut p) = sample("+A");
    fs::create_dir(p.mods.join("B_separator")).unwrap();
    let next = names(&["X_separator", "B_separator", "A"]);
    assert!(p.commit(Some(&next), &HashSet::new()).is_err());
    assert!(!p.mods.join("X_separator").exists());
    assert_eq!(fs::read_to_string(&p.path).unwrap(), "+A");
}
#[test]
fn unrelated_backup() {
    let (_d, mut p) = sample("+A");
    fs::write(p.backup(), "+B").unwrap();
    assert!(p.commit(None, &HashSet::new()).is_err())
}
#[test]
fn moved() {
    let v = names(&["A", "B", "C"]);
    assert_eq!(
        profile::moved(&v, &names(&["A", "X_separator", "B", "C"])),
        HashSet::from(["X_separator".into()])
    );
    assert_eq!(
        profile::moved(&v, &names(&["C", "A", "B"])),
        HashSet::from(["C".into()])
    )
}
#[test]
fn endpoints() {
    for url in [
        "https://example.com/v1",
        "http://localhost:11434/v1",
        "http://[::1]:8090/",
    ] {
        assert!(ai::url_ok(url))
    }
    for url in [
        "https://user:pw@example.com",
        "http://example.org",
        "file:///tmp",
        "https://example.org/?key=x",
        "http://localhost.example.com",
    ] {
        assert!(!ai::url_ok(url))
    }
}
#[test]
fn keys() {
    let c = Settings {
        key: "secret-test".into(),
        ..Default::default()
    };
    assert!(!serde_json::to_string(&c).unwrap().contains("secret-test"));
    assert!(
        serde_json::from_str::<Settings>(r#"{"key":"invalid"}"#)
            .unwrap()
            .key
            .is_empty()
    )
}
#[test]
fn model() {
    let v = names(&["A", "B", "C"]);
    let locked = HashSet::from(["B".into()]);
    assert_eq!(
        ai::decode("[2,0,1]", &v, &locked, true).unwrap(),
        names(&["C", "B", "A"])
    );
    for bad in [
        "[1,2]",
        "[0,0,2]",
        "[0,1,2,3]",
        "[false,1,2]",
        "[0,1,2,\"X_separator\"]",
        "hello",
    ] {
        assert!(ai::decode(bad, &v, &locked, true).is_err())
    }
    assert!(ai::decode("[0,1,2,\"X_separator\"]", &v, &locked, false).is_ok())
}
#[test]
fn local_http() {
    let server = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    let cfg = Settings {
        provider: 5,
        custom: format!("http://{}/v1", server.local_addr().unwrap()),
        ..Default::default()
    };
    let t = std::thread::spawn(move || {
        let (mut sock, _) = server.accept().unwrap();
        let mut r = BufReader::new(&mut sock);
        let mut len = 0;
        loop {
            let mut line = String::new();
            assert_ne!(r.read_line(&mut line).unwrap(), 0);
            if line == "\r\n" {
                break;
            }
            if let Some(s) = line.to_lowercase().strip_prefix("content-length: ") {
                len = s.trim().parse().unwrap()
            }
        }
        let mut data = vec![0; len];
        r.read_exact(&mut data).unwrap();
        assert!(String::from_utf8_lossy(&data).contains("Test mod"));
        let payload = r#"{"choices":[{"message":{"content":"[1,0]"}}]}"#;
        write!(
            sock,
            "HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\n{}",
            payload.len(),
            payload
        )
        .unwrap()
    });
    let order = ai::request(
        cfg,
        names(&["A", "Test mod"]),
        HashSet::new(),
        Arc::new(AtomicBool::new(false)),
    )
    .unwrap();
    assert_eq!(order, names(&["Test mod", "A"]));
    t.join().unwrap()
}
