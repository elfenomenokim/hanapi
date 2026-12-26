"""Project the shared providers into a standalone source distribution and wheel."""
import json
import re
import os
import subprocess
import sys
import sysconfig
from pathlib import Path
import tempfile

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


MODULES = """_common _ranking access command_schema company_profile ecos foodsafety gg its kev kipris kobis
kosis krdata public_lookups seoul seoul_bus seoul_subway subway_timetable weather_extras""".split()
SPECS = """foodsafety gg_services kamis_codes kipris kobis krx law law-arguments opendart qnet_professional_codes
seoul_places weather_places""".split()


def portable(value):
    """Keep API shapes, licences and dates, not account decisions or test logs."""
    if isinstance(value, list):
        return [portable(item) for item in value]
    if not isinstance(value, dict):
        return 'hanapi' if value == 'atlas-public-data' else value
    skip = {'approval', 'last_verified', 'evidence', 'notes', 'configured_on', 'expiry',
            'smoke_opt_in', 'sample_url_template', 'applicant', 'state'}
    result = {k: portable(v) for k, v in value.items() if k not in skip and k != 'verified'}
    if isinstance(value.get('verified'), dict) and value['verified'].get('at'):
        result['verified'] = {'at': value['verified']['at']}  # date-relative sample defaults
    return result


class SharedProviders(BuildHookInterface):
    def initialize(self, version, build_data):
        root = Path(self.root)
        packed = (root / 'hanapi/commands.json').is_file()
        source = root.parent
        self.staging = tempfile.TemporaryDirectory(prefix='hanapi-')
        included = build_data['force_include']

        def stage(path, text):
            staged = Path(self.staging.name) / path
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_text(text, encoding='utf-8')
            included[str(staged)] = 'hanapi/' + path

        native = root / 'hanapi/native' if packed else source.parent / 'feno-search/native'
        if not packed:
            manifest = (native / 'Cargo.toml').read_text(encoding='utf-8')
            manifest = re.sub(r'(?ms)^\[\[bin\]\].*?(?=^\[)', '', manifest)
            stage('native/Cargo.toml', manifest + '\n[[bin]]\nname = "hanapi-law"\npath = "src/bin/hanapi-law.rs"\n')
            for path in (native / 'Cargo.lock', native / 'src/bin/hanapi-law.rs',
                         *sorted((native / 'src/law_native').iterdir())):
                stage('native/' + path.relative_to(native).as_posix(), path.read_text(encoding='utf-8'))
            native = Path(self.staging.name) / 'native'
        if self.target_name == 'wheel':
            # Do not ship the workspace CLI or compile in the source checkout.
            build_dir = Path(self.staging.name) / 'cargo-target'
            env = {**os.environ, 'CARGO_TARGET_DIR': str(build_dir)}
            command = ['cargo', 'build', '--locked', '--release', '--bin', 'hanapi-law',
                       '--manifest-path', str(native / 'Cargo.toml')]
            output = build_dir
            tag = sysconfig.get_platform().replace('-', '_').replace('.', '_')
            target = env.get('HANAPI_CARGO_TARGET')
            if target:
                arch = {'aarch64-apple-darwin': 'arm64', 'x86_64-apple-darwin': 'x86_64'}.get(target)
                if arch and sys.platform == 'darwin':
                    # Tie the wheel tag to the deployment target we actually build.
                    env['MACOSX_DEPLOYMENT_TARGET'] = '11.0'
                    tag = 'macosx_11_0_' + arch
                elif target == 'x86_64-unknown-linux-gnu' and os.name == 'posix':
                    # Raw cross build; auditwheel chooses and repairs the final platform tag.
                    tag = 'linux_x86_64'
                else:
                    raise ValueError('Unsupported HANAPI_CARGO_TARGET for this build host')
                command += ['--target', target]
                output /= target
            subprocess.run(command, env=env, check=True)
            leaf = 'hanapi-law.exe' if os.name == 'nt' else 'hanapi-law'
            included[str(output / 'release' / leaf)] = 'hanapi/bin/' + leaf
            build_data['pure_python'] = False
            build_data['tag'] = 'py3-none-' + tag
            for path, target in list(included.items()):
                if target.startswith('hanapi/native/'):
                    del included[path]
        if packed:
            return  # The sdist already contains the projected provider code and registry.

        def emit(path, data):
            stage(path, json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n')

        def read(path):
            return json.loads((source / path).read_text(encoding='utf-8'))

        for name in MODULES:
            path = 'scripts/' + name + '.py'
            code = (source / path).read_text(encoding='utf-8')
            # Engines and tools of our own workspace stay out of the public package.
            code = re.sub(r'(?ms)^ *# workspace only\b.*?^ *# end workspace only\n', '', code)
            stage(path, code.replace("'atlas-public-data'", "'hanapi'"))
        for name in SPECS:
            path = 'specs/' + name + '.json'
            emit(path, portable(read(path)))
        emit('catalog.json', portable(read('catalog.json')))
        commands = [row for row in read('commands.json')['commands']
                    if row['id'].startswith('law.') or Path(row['command'].split()[0]).stem in MODULES]
        notes = {'kipris.call': '제품별 승인과 한도는 개별 이용계약을 확인하세요.',
                 'foodsafety.ingredients': 'C002 서비스 별도 활용신청이 필요합니다. 원재료명은 함량을 포함하지 않습니다.',
                 'krdata.datasets': '데이터셋 목록입니다. 이용 승인 여부는 본인 계정에서 확인하세요.'}
        # Replace site examples, not user's queries. Keep command syntax executable.
        examples = {
            'krdata.company-profile': 'krdata.py company-profile --bno 1248100998',
            'krdata.nps': 'krdata.py nps --bno 1248100998',
            'krdata.biz-status': 'krdata.py biz-status --bno 1248100998',
            'krdata.hospitals': 'krdata.py hospitals --region 서울 --city 종로구 --department 피부과 --rows 3',
            'krdata.apt-trades': 'krdata.py apt-trades --region 11110 --month 202610',
            'krdata.weather.current': 'krdata.py weather --lat 37.5665 --lon 126.9780',
            'krdata.weather': 'krdata.py weather 서울 --days 1',
            'kipris.applicant': 'kipris.py applicant 삼성전자',
        }
        questions = {
            'krdata.company-profile': ['사업자번호로 회사 프로필 조회', '이 회사 재무와 직원 수 알려줘'],
            'krdata.nps': ['사업장 국민연금 가입자 수', '회사 월별 국민연금 고지금액'],
            'krdata.apt-trades': ['아파트 최근 매매 가격', '서울 종로구 아파트 실거래가'],
            'krdata.apt-rents': ['아파트 전월세 실거래', '아파트 전세 월세 거래 가격'],
            'krdata.apt-complex': ['아파트 단지 코드 검색', '아파트 주소와 단지 정보'],
            'krdata.apt-costs': ['아파트 관리비 얼마나 나와', '단지 월별 관리비'],
            'kipris.applicant': ['삼성전자 출원 특허 수', '특허 출원 몇 건'],
        }
        for row in commands:
            ident = row['id']
            # Provider access is per user. Do not publish the build account's status.
            row['status'] = 'unverified'
            if '--live' in row['command'] and ident.startswith(('foodsafety.', 'krdata.')):
                if 'FOODSAFETY_API_KEY' not in row['keys']:
                    row['keys'].append('FOODSAFETY_API_KEY')
                row['limits_ko'] = '식품안전나라는 API만 사용합니다. 제공 시간은 06–19시 KST이며 서비스별 한도가 있습니다.'
                if ident == 'krdata.recipes':
                    row['limits_ko'] += ' 버섯 자료는 출처표시·비상업 조건입니다. 출처별 성공 여부를 확인하세요.'
                if ident == 'foodsafety.recipes':
                    row['title_ko'] = '요리명과 재료로 레시피 검색'
                    row['questions_ko'] = ['두부 요리법 검색', '재료로 레시피 찾기']
                    row['keywords'] = ['두부', '요리', '재료']
                    row['keywords_ko'] = ['레시피', '요리법', '재료', '반찬']
                if ident == 'foodsafety.health':
                    row['title_ko'] = '건강기능식품 인정·섭취량 조회'
                if ident == 'foodsafety.recalls':
                    row['title_ko'] = '식품 회수목록'
            if ident in examples:
                row['example'] = 'scripts/' + examples[ident]
            if ident in questions:
                row['questions_ko'] = questions[ident]
            if ident in notes:
                row['limits_ko'] = notes[ident]
            if isinstance(row.get('quota'), dict):
                row['quota'].pop('expires', None)
            if ident == 'its.road-events':
                row['quota']['scope'] = 'ITS eventInfo'
                row['limits_ko'] = '사고·공사·기상·통제 현황입니다. 10분 캐시와 일 10회 상한을 적용합니다. 시각은 KST입니다.'
            if ident == 'krdata.stock':
                row['command'] = 'scripts/krdata.py stock (--code {종목코드} | --name {종목명}) [--date YYYYMMDD]'
                row['limits_ko'] = '정확한 종목명이나 6자리 코드로 조회합니다. 날짜를 생략하면 최근 14일 중 최신 공개 종가입니다.'
        emit('commands.json', {'commands': commands})
        keys = read('keys.json')
        for name in ('MAFRA_API_KEY', 'FOODSAFETY_API_KEY'):
            keys[name]['keyless_alternative'] = None
        keys['GG_OPENAPI_KEY']['keyless_alternative'] = 'hanapi run gg.search and gg.info use the offline service index.'
        used = [key for row in commands for key in row['keys']]
        emit('keys.json', {k: dict(v, unlocks=used.count(k)) for k, v in keys.items() if k in used})

    def finalize(self, version, build_data, artifact_path):
        if hasattr(self, 'staging'):
            self.staging.cleanup()
