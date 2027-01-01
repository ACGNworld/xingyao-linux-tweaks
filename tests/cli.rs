use std::{fs, process::Command};

#[test]
fn config_roundtrip() {
    let dir = std::env::temp_dir().join(format!("xingyao-test-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let call = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_xingyao-ptl-ctl"))
            .env("XDG_CONFIG_HOME", &dir)
            .args(args)
            .output()
            .unwrap()
    };
    let config = || String::from_utf8(call(&["config"]).stdout).unwrap();
    let defaults = config();
    assert!(defaults.contains("auto = true"));
    assert!(defaults.contains("hz = 120"));
    assert!(defaults.contains("power-saver"));
    assert!(call(&["config", "auto", "off"]).status.success());
    assert!(call(&["config", "delay", "0"]).status.success());
    assert!(!call(&["config", "delay", "121"]).status.success());
    assert!(config().contains("delay = 0"));
    assert!(call(&["config", "ac", "60", "balanced"]).status.success());
    let saved = config();
    assert!(saved.contains("auto = false"));
    assert!(saved.contains("balanced"));
    assert!(
        !call(&["config", "ac", "144", "performance"])
            .status
            .success()
    );
    assert_eq!(config(), saved);
    fs::remove_dir_all(dir).unwrap();
}
