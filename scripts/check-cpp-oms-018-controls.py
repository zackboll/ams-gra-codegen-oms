#!/usr/bin/env python3
"""CPP-OMS-018 negative controls: break the analysis and require detection.

Each mutant applies one plausible wrong rule to a scratch copy of the
workspace and runs the synthetic suite. A mutant is detected only when the
suite builds and then fails; a mutant that does not apply or does not compile
is an error. The unmodified copy must pass first. The source tree is not
modified.

Usage: scripts/check-cpp-oms-018-controls.py [scratch-directory]
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
SOURCE = "crates/codegen-core/src/inhabitance.rs"
COMPONENTS = "    let components = recursive_components(&names, &edges, &dependencies);\n"

# (name, exact source text, replacement)
MUTANTS = (
    ("every-cyclic-type-is-uninhabitable", COMPONENTS,
     COMPONENTS + "    let mut types: Vec<TypeInhabitance<'_>> = types;\n"
     "    for member in components.iter().flat_map(|c| &c.members) {\n"
     "        types[index[*member]].outcome = Inhabitance::ProvenNoninhabitable;\n"
     "    }\n"),
    ("indirection-implies-inhabitance",
     "(Term::Node(target), Term::Node(target), None)",
     "{ let _ = target; (Term::True, Term::True, None) }"),
    ("inherited-members-are-ignored",
     "for field in members {",
     "for field in members.iter().filter(|_| segment.owner.name == declaration.name) {"),
    ("optional-and-repeated-dependencies-are-dropped",
     "let (target, name) = self.target(&field.type_ref.target)?;",
     "let (target, name) = self.target(&field.type_ref.target)"
     ".filter(|_| field.cardinality.min_occurs > 0)?;"),
    ("unknown-scalar-constraints-terminate",
     "if *constraints == ConstraintSet::default() {\n        return true;",
     "if constraints == constraints || named {\n        return true;"),
    ("unknown-member-constraints-terminate",
     "(TypeRefTarget::Named(_), Some(target)) if constrained =>",
     "(TypeRefTarget::Named(_), Some(target)) if constrained && target == usize::MAX =>"),
    ("enumeration-base-is-not-checked",
     "} else if !enumeration_base_supported(declaration) {",
     "} else if !enumeration_base_supported(declaration) && false {"),
    ("primitive-base-is-not-checked",
     "if !primitive_base_supported(declaration, *kind, self.declarations) {",
     "if !primitive_base_supported(declaration, *kind, self.declarations) && false {"),
    ("primitive-base-is-not-inherited",
     "Some(TypeRefTarget::Named(base)) => current = declarations[base],",
     "Some(TypeRefTarget::Named(_)) => return true,"),
    ("open-extension-point-is-proven-empty",
     "assumed: (world == GenerationWorld::OpenExtensions)",
     "assumed: (world == GenerationWorld::OpenExtensions && descendants.len() == usize::MAX)"),
)


def run_suite(tree, target):
    env = dict(os.environ, CARGO_TARGET_DIR=str(target))
    env.setdefault("CARGO_BUILD_JOBS", "4")
    env.setdefault("RUST_TEST_THREADS", "4")
    return subprocess.run(
        ["cargo", "test", "--offline", "--locked", "-p", "ams-gra-oms-codegen-core",
         "--test", "value_inhabitance"],
        cwd=tree, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def main():
    scratch = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()).resolve()
    tree, target = scratch / "tree", scratch / "target"
    if scratch == REPO or REPO in scratch.parents:
        sys.exit("scratch must be outside the repository")
    shutil.rmtree(tree, ignore_errors=True)
    listed = subprocess.check_output(
        ["git", "-C", REPO, "ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    for name in listed.decode().split("\0"):
        if name and (REPO / name).is_file():
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, tree / name)
    original = (tree / SOURCE).read_text()

    clean = run_suite(tree, target)
    if clean.returncode or "test result: ok." not in clean.stdout:
        print(clean.stdout)
        sys.exit("unmodified copy does not pass")
    print("PASS unmodified suite", flush=True)

    for name, old, new in MUTANTS:
        if original.count(old) != 1:
            sys.exit(f"mutant {name}: source text matched {original.count(old)} times")
        (tree / SOURCE).write_text(original.replace(old, new))
        result = run_suite(tree, target)
        failed = sorted(line.split()[1] for line in result.stdout.splitlines()
                        if line.startswith("test ") and line.endswith("FAILED"))
        if result.returncode == 0 or not failed or "test result: FAILED" not in result.stdout:
            print(result.stdout)
            sys.exit(f"mutant {name} was not detected by a failing test")
        print(f"DETECTED {name}: {' '.join(failed)}", flush=True)
    print(f"CPP_OMS_018_CONTROLS_COMPLETE mutants={len(MUTANTS)} detected={len(MUTANTS)}")


if __name__ == "__main__":
    main()
