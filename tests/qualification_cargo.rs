//! Shared setup for integration tests that build a standalone generated consumer.

use std::{path::Path, process::Command};

pub fn initialize(repository: &Path, directory: &Path) {
    let output = Command::new("python3")
        .arg(repository.join("scripts/qualification_cargo.py"))
        .arg("init")
        .arg(directory)
        .output()
        .expect("initialize standalone qualification package");
    assert!(
        output.status.success(),
        "standalone Cargo setup failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
}
