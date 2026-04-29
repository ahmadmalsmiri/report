try:
    from curl_cffi import requests
    USE_CURL = True
except ImportError:
    import requests
    USE_CURL = False

import json, re, uuid, time
from datetime import datetime

# Global Config
UA_WEB = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36'
APP_ID = '936619743392459'
ASBD_ID = '359341'
FRX_URL = 'https://www.instagram.com/api/v1/web/reports/get_frx_prompt/'
SYNC_URL = 'https://www.instagram.com/api/v1/web/reports/log_tag_selected/'
NAV_CHAIN = 'PolarisProfilePostsTabRoot:profilePage:1:chevron_button,PolarisProfilePostsTabRoot:profilePage:1:report_button'

# Bot UI Mapping (Matches sequence in apex_bot.py)
REPORT_TYPES = {
    1: {'en': 'Spam', 'ar': 'سبام / محتوى غير مرغوب فيه'},
    2: {'en': 'Nudity', 'ar': 'عري أو إباحية'},
    3: {'en': 'Bullying (Me)', 'ar': 'تنمر (عليّ)'},
    4: {'en': 'Bullying (Someone)', 'ar': 'تنمر (على شخص أعرفه)'},
    5: {'en': 'Bullying (Other)', 'ar': 'تنمر (شخص آخر)'},
    6: {'en': 'Self-Harm', 'ar': 'إيذاء النفس / انتحار'},
    7: {'en': 'Violence (Threat)', 'ar': 'تهديد'},
    8: {'en': 'Violence (Org)', 'ar': 'عنف رابع'},
    9: {'en': 'Human Exploitation', 'ar': 'استغلال'},
    10: {'en': 'Hate Speech', 'ar': 'هيت'},
    11: {'en': 'Violence (Encouraging)', 'ar': 'عنف اول'},
    12: {'en': 'Violence (Graphic)', 'ar': 'عنف ثالث'},
    13: {'en': 'Animal Abuse', 'ar': 'عنف ثاني'},
    14: {'en': 'Hate Symbols', 'ar': 'رموز كراهية'},
    15: {'en': 'Selling (Drugs)', 'ar': 'مخدرات'},
    16: {'en': 'Selling (Weapons)', 'ar': 'اسلحه'},
    17: {'en': 'Selling (Tobacco)', 'ar': 'تبغ توباكو'},
    18: {'en': 'Selling (Other)', 'ar': 'بيع سلع محظورة'},
    19: {'en': 'Nudity (Porn)', 'ar': 'اباحي ثاني'},
    20: {'en': 'Sexual Exploitation', 'ar': 'اباحي اول'},
    21: {'en': 'Private Images', 'ar': 'اباحي ثالث'},
    22: {'en': 'Child Abuse', 'ar': 'إساءة للأطفال'},
    23: {'en': 'Prostitution', 'ar': 'اباحي رابع'},
    24: {'en': 'Scam (Financial)', 'ar': 'سكام اول'},
    25: {'en': 'Scam (Gifts)', 'ar': 'سكام ثاني'},
    26: {'en': 'Scam (Charity)', 'ar': 'سكام ثالث'},
    27: {'en': 'Impersonation (Me)', 'ar': 'انتحال شخصيتي'},
    28: {'en': 'Impersonation (Known)', 'ar': 'انتحال صديقي'},
    29: {'en': 'Copyright', 'ar': 'انتهاك حقوق طبع'},
    30: {'en': 'Trademark', 'ar': 'علامة تجارية'},
    31: {'en': 'Privacy', 'ar': 'خصوصية'},
    32: {'en': 'Health', 'ar': 'صحة / معلومات طبية مضللة'},
    33: {'en': 'Scam (Other)', 'ar': 'سكام رابع'},
    34: {'en': 'Impersonation (Famous)', 'ar': 'انتحال شخص مشهور'},
    35: {'en': 'Impersonation (Business)', 'ar': 'انتحال نشاط تجاري'},
    61: {'en': 'Under 13', 'ar': 'أقل من 13 سنة'},
}

# Comprehensive Tag Chains (Ported from cn_fixed.py & report_clean.py)
TAG_CHAINS = {
    1: ['ig_report_account','ig_spam','ig_spam-spam_account'],
    2: ['ig_report_account','ig_its_inappropriate','ig_nudity_or_sexual_content'],
    3: ['ig_report_account','ig_its_inappropriate','ig_bullying_or_harassment','bullying_or_harassment-me'],
    4: ['ig_report_account','ig_its_inappropriate','ig_bullying_or_harassment','bullying_or_harassment-someone_else'],
    5: ['ig_report_account','ig_its_inappropriate','ig_bullying_or_harassment'],
    6: ['ig_report_account','ig_its_inappropriate','suicide_or_self_harm_or_eating_disorder_concern','suicide_or_self_harm_concern-suicide_or_self_injury'],
    7: ['ig_report_account','ig_its_inappropriate','ig_violence'],
    8: ['ig_report_account','ig_its_inappropriate','ig_violence'],
    9: ['ig_report_account','ig_its_inappropriate','ig_violence'],
    10: ['ig_report_account','ig_its_inappropriate','ig_hate_speech_or_symbols','hate_speech_or_symbols-hate_speech'],
    11: ['ig_report_account','ig_its_inappropriate','ig_violence'],
    12: ['ig_report_account','ig_its_inappropriate','ig_violence'],
    13: ['ig_report_account','ig_its_inappropriate','ig_violence'],
    14: ['ig_report_account','ig_its_inappropriate','ig_hate_speech_or_symbols','hate_speech_or_symbols-hate_speech'],
    15: ['ig_report_account','ig_its_inappropriate','ig_selling_illegal_or_regulated_goods'],
    16: ['ig_report_account','ig_its_inappropriate','ig_selling_illegal_or_regulated_goods'],
    17: ['ig_report_account','ig_its_inappropriate','ig_selling_illegal_or_regulated_goods'],
    18: ['ig_report_account','ig_its_inappropriate','ig_selling_illegal_or_regulated_goods'],
    19: ['ig_report_account','ig_its_inappropriate','ig_nudity_or_sexual_content'],
    20: ['ig_report_account','ig_its_inappropriate','ig_nudity_or_sexual_content'],
    21: ['ig_report_account','ig_its_inappropriate','ig_nudity_or_sexual_content'],
    22: ['ig_report_account','ig_its_inappropriate','ig_nudity_or_sexual_content'],
    23: ['ig_report_account','ig_its_inappropriate','ig_nudity_or_sexual_content'],
    24: ['ig_report_account','ig_its_inappropriate','ig_scam_or_fraud','scam_or_fraud-investment_scam'],
    25: ['ig_report_account','ig_spam','ig_spam-spam_account'],
    26: ['ig_report_account','ig_its_inappropriate','ig_false_information'],
    27: ['ig_report_account','ig_pretending_to_be_someone','ig_pretending_to_be_someone-me'],
    28: ['ig_report_account','ig_pretending_to_be_someone','ig_pretending_to_be_someone-someone_else'],
    29: ['ig_report_account','ig_its_inappropriate','ig_intellectual_property'],
    30: ['ig_report_account','ig_its_inappropriate','ig_intellectual_property'],
    31: ['ig_report_account','ig_its_inappropriate','ig_privacy_concerns'],
    32: ['ig_report_account','ig_its_inappropriate','suicide_or_self_harm_or_eating_disorder_concern'],
    33: ['ig_report_account','ig_its_inappropriate','ig_scam_or_fraud'],
    34: ['ig_report_account','ig_pretending_to_be_someone','ig_pretending_to_be_someone-someone_else'],
    35: ['ig_report_account','ig_pretending_to_be_someone'],
    61: ['ig_report_account','under_age'],
    99: ['ig_report_account','ig_its_inappropriate']
}

def log_error(msg, resp=None):
    with open('engine_error.log', 'a', encoding='utf-8') as f:
        now = datetime.now().strftime('%H:%M:%S')
        f.write(f"[{now}] {msg}\n")
        if resp is not None:
            try: body = resp.text[:500]
            except: body = "Binary/NoText"
            f.write(f"Status: {resp.status_code}\nBody: {body}\n")
        f.write("-" * 30 + "\n")

def extract_tokens(html, sess):
    tk = {'rev': '1037179354', 'csrf': sess.cookies.get('csrftoken', ''), 'fb_dtsg': '', 'claim': sess.cookies.get('ig_nrcb', ''), 'jazoest': '26738', 'lsd': 'AVp_xXpX'}
    try:
        m = re.search(r'"csrf_token":"(.*?)"', html); tk['csrf'] = m.group(1) if m else tk['csrf']
        m = re.search(r'"rev":(\d+)', html); tk['rev'] = m.group(1) if m else tk['rev']
        for p in [r'\["DTSGInitData",\[\],\{"token":"(.*?)"\}', r'\["DTSGInitialData",\[\],\{"token":"(.*?)"\}', r'"token":"(NAf[^"]+)"', r'\"fb_dtsg\":\"(.*?)\"']:
            m = re.search(p, html)
            if m: tk['fb_dtsg'] = m.group(1).split('",')[0].split('"')[0]; break
        for p in [r'\["LSD",\[\],\{"token":"(.*?)"\}', r'\"lsd\":\"(.*?)\"', r'token":"(AV[^"]+)"']:
            m = re.search(p, html)
            if m: tk['lsd'] = m.group(1); break
        m = re.search(r'"claim":"(.*?)"', html); tk['claim'] = m.group(1) if m else tk['claim']
        m = re.search(r'jazoest=(\d+)', html) or re.search(r'"jazoest":"(\d+)"', html)
        if m: tk['jazoest'] = m.group(1)
    except: pass
    return tk

def create_session(sid):
    import urllib.parse
    if sid.startswith('sessionid='):
        sid = sid.split('=', 1)[1]
    sid = urllib.parse.unquote(sid)
    if USE_CURL:
        sess = requests.Session(impersonate="chrome120")
    else:
        sess = requests.Session()
    sess.cookies.set('sessionid', sid, domain='.instagram.com')
    return sess

def resolve_user_id(sid, username):
    sess = create_session(sid)
    try:
        r = sess.get(f'https://www.instagram.com/api/v1/users/web_profile_info/?username={username}', headers={'User-Agent': UA_WEB, 'x-ig-app-id': APP_ID}, timeout=10)
        if r.status_code == 200: return str(r.json()['data']['user']['id'])
    except: pass
    try:
        r = sess.get(f'https://www.instagram.com/{username}/', headers={'User-Agent': UA_WEB}, timeout=10)
        m = re.search(r'"profile_id":"(\d+)"', r.text) or re.search(r'profilePage_(\d+)', r.text)
        if m: return m.group(1)
    except: pass
    return None

def best_tag(desired, server_opts):
    if not server_opts: return desired
    if desired in server_opts: return desired
    for opt in server_opts:
        if desired in opt or opt in desired: return opt
    key = desired.split('_')[-1]
    for opt in server_opts:
        if key in opt: return opt
    return server_opts[0]

def get_srv_options(rj):
    opts = []
    seen = set()
    def walk(o):
        if isinstance(o, dict):
            for key in ['options', 'report_tags', 'action_buttons', 'selectable_items', 'items']:
                lst = o.get(key, [])
                if isinstance(lst, list):
                    for item in lst:
                        if isinstance(item, dict):
                            tag = item.get('tag_type') or item.get('tag') or item.get('id') or item.get('value')
                            if tag and str(tag) not in seen:
                                seen.add(str(tag)); opts.append(str(tag))
            for v in o.values(): walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(rj)
    return opts

def send_report(sid, tid, username, report_id):
    sess = create_session(sid)
    try:
        r_h = sess.get(f'https://www.instagram.com/{username}/', headers={'User-Agent': UA_WEB}, timeout=15)
        tk = extract_tokens(r_h.text, sess)
    except: return False, "NoTokens"

    wsid = ':'.join(uuid.uuid4().hex[:6] for _ in range(3))
    hdrs = {
        'authority': 'www.instagram.com', 'accept': '*/*', 'content-type': 'application/x-www-form-urlencoded',
        'origin': 'https://www.instagram.com', 'referer': f'https://www.instagram.com/{username}/',
        'user-agent': UA_WEB, 'x-asbd-id': ASBD_ID, 'x-csrftoken': tk['csrf'], 'x-ig-app-id': APP_ID,
        'x-ig-www-claim': tk['claim'], 'x-instagram-ajax': tk['rev'], 'x-requested-with': 'XMLHttpRequest', 'x-web-session-id': wsid
    }

    def sync(resp):
        nonlocal hdrs, tk
        nc = resp.headers.get('x-ig-set-www-claim') or resp.headers.get('X-IG-Set-WWW-Claim')
        if nc and nc != '0': hdrs['x-ig-www-claim'] = nc; tk['claim'] = nc
        ncs = resp.cookies.get('csrftoken')
        if ncs: hdrs['x-csrftoken'] = ncs; tk['csrf'] = ncs

    desired_tags = TAG_CHAINS.get(report_id, TAG_CHAINS[99])
    
    # 1. INIT
    try:
        r = sess.post(FRX_URL, headers=hdrs, data={
            'container_module': 'profilePage', 'entry_point': '1', 'location': '2', 'object_id': str(tid), 'object_type': '5',
            'frx_prompt_request_type': '1', 'logging_extra': json.dumps({'navigation_chain': NAV_CHAIN}),
            'jazoest': tk['jazoest'], 'fb_dtsg': tk['fb_dtsg'], 'lsd': tk['lsd']
        }, timeout=30)
        sync(r); rj = r.json()
    except Exception as e: 
        log_error(f"NetworkError in INIT: {e}")
        return False, f"NetworkError: {e}"

    if rj.get('status') != 'ok': return False, "InitBlocked"
    
    rc = rj.get('context') or rj.get('frx_context') or (rj.get('response') or {}).get('context')
    if not rc: return False, "NoContext"
    
    co = json.loads(rc) if isinstance(rc, str) else rc
    ixt = co.get('ixt_context_from_www', '')
    
    frx_ctx_base = {
        'location': 'ig_profile', 'entry_point': 'chevron_button', 'session_id': str(uuid.uuid4()), 'tags': [],
        'object': json.dumps({'user_id': str(tid)}, separators=(',', ':')), 'locale': 'en_US', 'app_platform': 11,
        'extra_data': {'container_module': 'profilePage', 'app_id': int(APP_ID), 'logging_extra': json.dumps({'navigation_chain': NAV_CHAIN})},
        'frx_feedback_submitted': False, 'ufo_key': 'ufo-'+str(uuid.uuid4()),
        'additional_data': {'is_ixt_session': True, 'frx_validation_ent': 'IGEntUser'}
    }
    
    acc, srv_opts, des_ptr = [], get_srv_options(rj), 0
    final_success = False

    for step in range(12):
        if des_ptr < len(desired_tags):
            tag = best_tag(desired_tags[des_ptr], srv_opts)
            des_ptr += 1
        elif srv_opts: tag = srv_opts[0]
        else: break
        
        ctx_str = json.dumps({'tags': list(acc), 'ixt_context_from_www': ixt, 'frx_context_from_www': json.dumps(frx_ctx_base, separators=(',', ':'))}, separators=(',', ':'))
        
        sess.post(SYNC_URL, headers=hdrs, data={'context': ctx_str, 'selected_tag_type': tag, 'jazoest': tk['jazoest'], 'fb_dtsg': tk['fb_dtsg'], 'lsd': tk['lsd']}, timeout=15)
        
        r = sess.post(FRX_URL, headers=hdrs, data={
            'container_module': 'profilePage', 'entry_point': '1', 'location': '2', 'object_id': str(tid), 'object_type': '5',
            'context': ctx_str, 'selected_tag_types': json.dumps([tag]), 'frx_prompt_request_type': '2',
            'logging_extra': json.dumps({'navigation_chain': NAV_CHAIN}), 'jazoest': tk['jazoest'], 'fb_dtsg': tk['fb_dtsg'], 'lsd': tk['lsd']
        }, timeout=30)
        sync(r); rj = r.json()
        
        nr = rj.get('context') or rj.get('frx_context') or (rj.get('response') or {}).get('context')
        if nr:
            no = json.loads(nr) if isinstance(nr, str) else nr
            ni = no.get('ixt_context_from_www')
            if ni: ixt = ni
        
        if tag not in acc: acc.append(tag)
        frx_ctx_base['tags'] = list(acc)
        
        if rj.get('status') != 'ok': return False, "StepError"
        
        inner = rj.get('response', {})
        if rj.get('frx_feedback_submitted') is True or inner.get('frx_feedback_submitted') is True or '"submitted":"1"' in r.text or '"submitted":true' in r.text:
            final_success = True
        
        srv_opts = get_srv_options(rj)
        if not srv_opts: break
            
    if final_success: return True, "Success"
    return False, "GhostSuccessDetected"
