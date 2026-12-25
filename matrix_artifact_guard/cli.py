"""Local command-line interface; no subprocess, network or workflow execution."""
import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .analysis import WorkflowReport, analyze
from .workflow_yaml import WorkflowError, read_workflow

MAX_FILES = 64

MESSAGES = {
    "en": {
        "potential_collisions": "POTENTIAL COLLISION",
        "incomplete": "INCOMPLETE",
        "no_known_collision": "No repeated name among supported uploads",
        "invalid": "INVALID INPUT",
        "warnings": "Unresolved",
        "summary": "Named uploads",
        "step": "step",
        "instance": "instance",
        "overwrite": "overwrite: true (replacement possible)",
        "note": "Static risk only; the runner, file matches, permissions, order, and actual uploads were not evaluated.",
        "no_files": "No .yml or .yaml workflow files found.",
        "too_many": "More than 64 workflow files; specify a narrower input.",
        "input_error": "Cannot read the selected workflow file or directory.",
    },
    "tr": {
        "potential_collisions": "OLASI AD ÇAKIŞMASI",
        "incomplete": "EKSİK ANALİZ",
        "no_known_collision": "Desteklenen yüklemelerde yinelenen ad bulunmadı",
        "invalid": "GEÇERSİZ GİRDİ",
        "warnings": "Belirsiz",
        "summary": "Adı çözümlenen yüklemeler",
        "step": "adım",
        "instance": "örnek",
        "overwrite": "overwrite: true (değiştirme olası)",
        "note": "Yalnızca statik risk; çalıştırıcı, eşleşen dosyalar, izinler, sıra ve gerçek yüklemeler değerlendirilmedi.",
        "no_files": ".yml veya .yaml iş akışı dosyası bulunamadı.",
        "too_many": "64'ten fazla iş akışı var; daha dar bir girdi seçin.",
        "input_error": "Seçilen iş akışı dosyası veya dizini okunamadı.",
    },
}


REASONS = {
    "matrix_value_unsupported": ("Unsupported matrix value", "Desteklenmeyen matris değeri"),
    "matrix_mapping_unsupported": ("Dynamic or unsupported matrix", "Dinamik veya desteklenmeyen matris"),
    "matrix_key_unsupported": ("Unsupported matrix key", "Desteklenmeyen matris anahtarı"),
    "matrix_key_ambiguous": ("Matrix keys differ only by case", "Yalnızca harf büyüklüğü farklı matris anahtarları"),
    "matrix_include_exclude_unsupported": ("Unsupported include/exclude", "Desteklenmeyen include/exclude"),
    "matrix_limit": ("Matrix expansion limit exceeded", "Matris genişletme sınırı aşıldı"),
    "matrix_axis_unsupported": ("Dynamic or unsupported matrix axis", "Dinamik veya desteklenmeyen matris ekseni"),
    "matrix_comparison_ambiguous": ("Ambiguous case or type comparison in include/exclude", "include/exclude alanında belirsiz harf veya tür karşılaştırması"),
    "matrix_empty": ("No concrete matrix rows", "Somut matris satırı yok"),
    "invalid_job": ("Invalid or unsupported job", "Geçersiz veya desteklenmeyen iş"),
    "invalid_step": ("Invalid or unsupported step", "Geçersiz veya desteklenmeyen adım"),
    "job_condition": ("Job condition is runtime-dependent", "İş koşulu çalışma zamanına bağlı"),
    "step_condition": ("Step condition is runtime-dependent", "Adım koşulu çalışma zamanına bağlı"),
    "dynamic_action": ("Dynamic action reference", "Dinamik action başvurusu"),
    "local_action": ("Local action not inspected", "Yerel action içeriği incelenmedi"),
    "reusable_workflow": ("Reusable workflow not inspected", "Yeniden kullanılabilir iş akışı incelenmedi"),
    "upload_version_unsupported": ("Unsupported upload-artifact version or reference", "Desteklenmeyen upload-artifact sürümü veya başvurusu"),
    "inputs_unknown": ("Missing or ambiguous action inputs", "Eksik veya belirsiz action girdileri"),
    "archive_unknown": ("archive:false or dynamic archive (filename may determine the artifact name)", "archive:false veya dinamik archive (adı dosya adı belirleyebilir)"),
    "overwrite_unknown": ("Dynamic or unsupported overwrite input", "Dinamik veya desteklenmeyen overwrite girdisi"),
    "default_name": ("No explicit name; the upstream default may collide", "Açık name yok; varsayılan ad çakışabilir"),
    "name_unknown": ("Unsupported, empty or dynamic name", "Desteklenmeyen, boş veya dinamik ad"),
    "path_unknown": ("Unsupported, empty or dynamic path", "Desteklenmeyen, boş veya dinamik path"),
    "output_limit": ("Report volume limit reached; analysis stopped", "Rapor boyutu sınırına ulaşıldı; analiz durdu"),
    "candidate_limit": ("Upload candidate limit exceeded; analysis stopped", "Yükleme adayı sınırı aşıldı; analiz durdu"),
}


def parser():
    p = argparse.ArgumentParser(
        prog="matrix-artifact-guard",
        description="Locally find potential artifact name collisions in static GitHub Actions workflows.",
        epilog="Exit: 0 no known collision or gaps; 1 potential collision; 2 invalid input; 3 incomplete.",
    )
    p.add_argument("path", nargs="?", type=Path, default=Path(".github/workflows"),
                   help="one YAML file or directory of YAML files (default .github/workflows)")
    p.add_argument("--json", action="store_true", help="emit versioned JSON")
    p.add_argument("--lang", choices=("en", "tr"), default="en", help="report language")
    p.add_argument("--allow-unknown", action="store_true",
                   help="make incomplete-only results exit 0; findings and errors still fail")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def workflow_files(path: Path) -> list[Path]:
    if path.is_symlink():
        raise WorkflowError("input_error")
    try:
        if path.is_file() and path.suffix.lower() in (".yaml", ".yml"):
            return [path]
        if path.is_dir():
            files = []
            for entry in path.iterdir():
                if entry.suffix.lower() in (".yaml", ".yml"):
                    files.append(entry)
                    if len(files) > MAX_FILES:
                        raise WorkflowError("too_many")
            if not files:
                raise WorkflowError("no_files")
            return sorted(files, key=lambda item: item.name)
    except OSError:
        raise WorkflowError("input_error") from None
    raise WorkflowError("input_error")


def esc(value):
    # JSON quoting avoids terminal control sequences from hostile YAML.
    return json.dumps(value, ensure_ascii=True, sort_keys=True)


def location_text(location, msg):
    where = esc(location.job)
    if location.step is not None:
        where += f" / {msg['step']} {location.step}"
    if location.instance is not None:
        where += f" / {msg['instance']} {location.instance}"
    return where


def print_report(report: WorkflowReport, language: str):
    msg = MESSAGES[language]
    print(f"{esc(report.file)}: {msg[report.status]}")
    for error in report.errors:
        print("  " + error)
    print(f"  {msg['summary']}: {report.named_uploads}")
    for name, occurrences in report.collisions.items():
        print(f"  {esc(name)} × {len(occurrences)}")
        for item in occurrences:
            annotation = f" [{msg['overwrite']}]" if item.overwrite else ""
            print(f"    {location_text(item.location, msg)} {esc(item.matrix)}{annotation}")
    for item in report.unknowns:
        explanation = REASONS.get(item.reason, (item.reason, item.reason))[language == "tr"]
        matrix = "" if item.matrix is None else " " + esc(item.matrix)
        print(f"  {msg['warnings']}: {location_text(item.location, msg)}: {explanation}{matrix}")


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    msg = MESSAGES[args.lang]
    reports = []
    try:
        files = workflow_files(args.path)
    except WorkflowError as error:
        reports.append(WorkflowReport(file=args.path.name or ".", errors=[msg.get(str(error), str(error))]))
    else:
        for path in files:
            try:
                data = read_workflow(path)
            except WorkflowError as error:
                reports.append(WorkflowReport(file=path.name, errors=[str(error)]))
            else:
                reports.append(analyze(data, path.name))
    if args.json:
        print(json.dumps({
            "schema_version": 1,
            "tool_version": __version__,
            "scope": "literal_direct_uploads_only",
            "workflows": [report.to_dict() for report in reports],
        }, ensure_ascii=True, sort_keys=True, indent=2))
    else:
        for report in reports:
            print_report(report, args.lang)
        print(msg["note"])
    if any(report.errors for report in reports):
        return 2
    if any(report.collisions for report in reports):
        return 1
    if any(report.unknowns for report in reports) and not args.allow_unknown:
        return 3
    return 0
