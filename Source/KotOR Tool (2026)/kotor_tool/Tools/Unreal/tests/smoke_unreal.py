"""Run via UE 5.6.1 -run=pythonscript -script=<this file> in an isolated project.
Set KOTOR_FX_SOURCE to the plugin Content/Python folder and KOTOR_FX_FIXTURES to
a directory containing copied K1 and K2 subfolders with model-ascii.mdl and PNGs.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import traceback
import uuid
import unreal as ue

sys.path.insert(0,os.environ['KOTOR_FX_SOURCE'])
from kotor_fx_import import convert
from kotor_fx_listener import process_job

root=Path(ue.Paths.get_project_file_path()).parent
results=[]
try:
    for game in (1,2):
        source=Path(os.environ['KOTOR_FX_FIXTURES'])/('K%d'%game)
        job=root/uuid.uuid4().hex
        shutil.copytree(source,job)
        original=hashlib.sha256((job/'model-ascii.mdl').read_bytes()).hexdigest()
        request={'protocol':'KotorFX/1','game':game,'resref':'fixture'}
        (job/'request.ready').write_text(json.dumps(request))
        process_job(job)
        answer=(job/'result.txt').read_text()
        assert answer.startswith('OK\n'),answer
        assert original==hashlib.sha256((job/'model-ascii.mdl').read_bytes()).hexdigest()
        report=json.loads((job/'conversion-report.json').read_text())
        assert ue.EditorAssetLibrary.does_asset_exist(report['asset'])
        # A claimed request cannot replay and existing assets remain present.
        process_job(job)
        assert (job/'result.txt').read_text()==answer
        results.append(report)
    invalid=root/uuid.uuid4().hex
    invalid.mkdir()
    (invalid/'request.ready').write_text('{"protocol":"execute","script":"bad"}')
    process_job(invalid)
    assert (invalid/'result.txt').read_text().startswith('ERROR\n')
    (root/'kotor-fx-smoke.json').write_text(json.dumps({'passed':True,'results':results},indent=2))
except Exception:
    (root/'kotor-fx-smoke-error.txt').write_text(traceback.format_exc())
    raise
