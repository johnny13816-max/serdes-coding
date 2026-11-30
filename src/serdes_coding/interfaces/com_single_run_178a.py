"""Run one saved 178A project config and export a new result directory."""

from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import shutil

from ..io.com_excel_io_178A import excel_to_config_178A
from ..models.com_model_178A import COM
from ..reporting.com_report_178A import COMReport178A


def run_saved_single(config_path: Path, output: Path, *, expected_sha256: str | None = None) -> None:
    """Read one saved workbook; never reuse or overwrite a result directory."""
    source = config_path.expanduser().resolve(strict=True)
    output = output.expanduser().resolve()
    if source.name.lower() != 'config.xlsx' or source.parent.name != '178A':
        raise ValueError('Select a saved cases/<case_id>/178A/config.xlsx.')
    before = sha256(source.read_bytes()).hexdigest()
    if expected_sha256 is not None and before != expected_sha256:
        raise RuntimeError('The saved project config changed after Run was selected; retry.')
    cfg = excel_to_config_178A(str(source), run_mode='single_run')
    from ..io.conversion.existing_project import runtime_mode_errors_178a
    errors = runtime_mode_errors_178a({'single_run': cfg}, modes=('single_run',))
    if errors:
        raise ValueError('; '.join(errors))
    if sha256(source.read_bytes()).hexdigest() != before:
        raise RuntimeError('The project config changed during loading; save and retry.')
    output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(source, output / 'config_input.xlsx')
    if sha256((output / 'config_input.xlsx').read_bytes()).hexdigest() != before:
        raise RuntimeError('The project config changed during copying; save and retry.')
    print(f'Project config: {source}', flush=True)
    print(f'Results: {output}', flush=True)
    print('Mode: 178A single_run; fixed filter values (not search ranges).', flush=True)
    status = COM(cfg).run(progress=True)
    cfg.export(str(output))
    status.export(str(output))
    COMReport178A(cfg, status).export_single_run(output)
    print(f'Single run complete. Final COM: {status.final_COM}', flush=True)
    print(f'Results: {output}', flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--expected-sha256')
    args = parser.parse_args()
    run_saved_single(args.config, args.output, expected_sha256=args.expected_sha256)


if __name__ == '__main__':
    main()
