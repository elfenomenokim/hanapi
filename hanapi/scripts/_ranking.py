"""Offline Korean command ranking shared by both CLI frontends."""
import math
import re


# --- ranking -------------------------------------------------------------
# Domain words (title_ko, keywords_ko, questions_ko) drive the match. Place names and
# filler words are weak signals so "영통 날씨" asks about weather, not about 영통.
FILLER = {
    '뭐', '뭐야', '뭔', '뭘', '무슨', '어떤', '어느', '어떻게', '어때', '어디', '어디서', '얼마', '얼마나', '몇',
    '알려', '알려줘', '보여', '보여줘', '해줘', '줘', '주세요', '좀', '지금', '이번',
    '있어', '있나', '있는', '있을까', '우리', '내', '제', '나', '혹시', '하는', '되는', '한', '할',
    '궁금', '궁금해', '싶어', '싶다', '같아', '관련', '대한', '관한', '정도',
}
SUFFIXES = sorted([
    '에서는', '으로는', '이라고', '에게서', '이에요', '인가요', '해주세요', '알려줘', '보여줘', '찾아줘', '해줘',
    '에서', '으로', '에게', '한테', '까지', '부터', '처럼', '보다', '이랑', '이나', '이고', '이면', '인데', '인가',
    '이야', '예요', '할까', '해요', '하고', '하면', '해서', '으면', '라고', '입니다', '이다', '인지', '일까',
    '은', '는', '이', '가', '을', '를', '의', '에', '로', '와', '과', '도', '만', '랑', '고', '야', '요',
], key=len, reverse=True)
PLACES = {
    '영통', '영통구', '수원', '수원시', '용인', '용인시', '성남', '성남시', '분당', '분당구', '판교', '광교', '구성',
    '기흥', '기흥구', '수지', '경기', '경기도', '서울', '서울시', '강남', '종로', '잠실', '세종로', '송파', '마포',
    '용산', '해운대', '오동도', '부산', '인천', '대전', '대구', '수인분당선', '신분당선',
    '분당선', '경강선', '한국',
}
# generic nouns that never identify a topic on their own: '택시 요금', '식당 추천' must not match.
# APD-HINT-1210: generic measurements, durations, conditions and seasons are also weak so
# "오늘 미세먼지" (time), "연차휴가 일수" (duration), "주휴수당 조건" (condition),
# "황사 오늘 심해" (severity) and "여름 휴가 여행지" (season) keep their real topic.
# '마스크' stays a topic on purpose: "미세먼지 마스크" must NOT match krdata.air.
WEAK = {'추천', '요금', '정보', '조회', '검색', '확인', '목록', '찾기', '찾아', '내역', '현황', '방법', '결과', '자료', '데이터', '관련', '신청', '계산',
        '오늘', '현재', '최신',
        '기간', '일수', '조건', '기준', '최소', '최대', '여부', '가능', '정도',
        '상태', '수치', '등급', '농도', '심해', '심한',
        '나중', '이후', '이전', '개월',
        '받을', '받을수', '받을수있음', '수있음',
        '여름', '겨울', '봄', '가을', '좋아', '나빠'}
# 'now' words are dropped from the topic words (FILLER) but still ask for the latest value:
# commands that declare 현재/최신값 as keywords get a boost (ecos.key-stats over ecos.search for "현재 기준금리")
RECENCY = {'현재', '지금', '오늘', '최신'}
LATEST_TERMS = {'현재', '최신값', '현재값'}
RECENCY_BOOST = 2.0
KEEP_WHOLE = {'어디까지', '어디쯤', '언제까지'}  # carry meaning that endings/filler rules would erase
ALIASES = {'찾아줘': '찾아'}
ONE_CHAR_OK = {'비', '눈', '약', '역', '쌀', '밥', '차', '집', '물', '표', '법'}
_VOCAB = set()  # protected domain terms from the catalog; filled per call by build_vocab
FIELD_WEIGHT = {'kw': 1.3, 'title': 1.0, 'q': 0.8, 'id': 0.5}
PLACE_FACTOR = 0.2
MIN_SCORE = 1.0
PATTERN_BOOST = 6.0  # a declared class pattern (any statute, any country) outranks keyword overlap


def raw_words(text):
    out = []
    for word in re.findall(r'[가-힣]+|[a-z]+|\d+|%', text.lower()):
        out.append('퍼센트' if word == '%' else word)
    return out


def build_vocab(entries):
    """Protected domain terms from the catalog (APD-HINT-1210).
    Whole keywords (spaces removed) plus their raw words, lowercased. Used to keep
    known compounds like 출산휴가/미세먼지 from particle stripping and to rejoin
    spaced compounds like "출산 휴가" -> 출산휴가."""
    vocab = set()
    for e in entries or []:
        for k in [*e.get('keywords_ko', []), *e.get('keywords', [])]:
            kl = k.lower().replace(' ', '')
            if kl:
                vocab.add(kl)
            for w in raw_words(k):
                if w:
                    vocab.add(w)
        for q in e.get('questions_ko', []):
            for w in raw_words(q):
                if w:
                    vocab.add(w)
        for w in raw_words(e.get('title_ko', '')):
            if w:
                vocab.add(w)
    return vocab


def normalize(text, vocab=None):
    """Domain words of a question: endings and filler stripped, digits dropped.
    APD-HINT-1210: a known catalog term is kept whole (출산휴가 keeps its 가),
    filler prefixes drop inflected forms (얼마나해 -> 얼마나), and adjacent words
    rejoin when the compound is a catalog term (출산 + 휴가 -> 출산휴가)."""
    global _VOCAB
    active = vocab if vocab is not None else _VOCAB
    words = []
    for word in raw_words(text):
        if word.isdigit():
            continue
        if re.fullmatch(r'[가-힣]+', word):
            word = ALIASES.get(word, word)
            if word in FILLER:
                continue
            # inflected filler (얼마나해/얼마나해야): starts with a multi-char filler
            if word not in FILLER and any(word.startswith(f) for f in FILLER if len(f) >= 2):
                continue
            if word in KEEP_WHOLE:
                words.append(word)
                continue
            if word in active:
                words.append(word)
                continue
            for _ in range(2):  # endings can stack: 위도경도로 -> 위도경도 -> 위도경
                for suffix in SUFFIXES:
                    if word.endswith(suffix) and len(word) - len(suffix) >= 2:
                        word = word[:-len(suffix)]
                        break
            if word in FILLER:
                continue
            if word in active:
                words.append(word)
                continue
            if len(word) == 1 and word not in ONE_CHAR_OK:
                continue
        words.append(word)
    if active:
        extra = []
        for i in range(len(words) - 1):
            joined = words[i] + words[i + 1]
            if joined in active and joined not in words and joined not in extra:
                extra.append(joined)
        words.extend(extra)
    return words


def is_place(word):
    return word in PLACES or (len(word) >= 3 and word.endswith('역') and re.fullmatch(r'[가-힣]+', word) is not None)


def field_words(row):
    legacy = [] if row.get('keywords_ko') else row.get('keywords', [])
    ids = [w for w in re.split(r'[.\-_]', row['id'].lower()) if w]
    return {
        'kw': [normalize(k) for k in [*row.get('keywords_ko', []), *legacy]],
        'title': [normalize(row['title_ko'])],
        'q': [normalize(q) for q in row['questions_ko']],
        'id': [ids],
    }


def pattern_hit(query, row):
    """A command that covers a whole class (any statute, any country) declares patterns_ko.
    A pattern hit is a class match, not a keyword match: it says the command can answer this
    shape of question, so it outranks keyword overlap but still needs the arguments checked."""
    patterns = row.get('patterns_ko') or []
    return any(re.search(pattern, query) for pattern in patterns)


def credit(word, words):
    best = 0.0
    compact = ''.join(words)
    if word in words:
        return 1.0
    if len(word) >= 2:
        if word in compact:
            best = 0.7
        elif any(len(w) >= 2 and w in word for w in words):
            best = 0.6
    return best


def word_credit(word, fields):
    best = 0.0
    kw_title = 0.0
    for name, groups in fields.items():
        for words in groups:
            c = credit(word, words) * FIELD_WEIGHT[name]
            best = max(best, c)
            if name in ('kw', 'title'):
                kw_title = max(kw_title, c)
    return best, kw_title


def rank(query, entries, strict=True):
    """[(score, id)] best first. strict: a command needs a topic word (not a place, not a generic noun)
    or a near-copy of a stored question; strict=False keeps the raw score for "nearest" hints."""
    global _VOCAB
    try:
        _VOCAB = build_vocab(entries)
    except Exception:  # noqa: BLE001 - vocab is an optimization; never break ranking
        pass
    words = [w for w in normalize(query)]
    if not words:
        return [(0.0, e['id']) for e in entries]
    all_fields = {e['id']: field_words(e) for e in entries}
    n = len(entries)
    weights = {}
    for word in dict.fromkeys(words):
        df = sum(1 for f in all_fields.values() if word_credit(word, f)[0] > 0)
        weights[word] = (math.log((n + 1) / (df + 1)) + 1) * (PLACE_FACTOR if is_place(word) else 1.0)
    domain = [w for w in dict.fromkeys(words) if not is_place(w)]
    scope_words = [*words, *raw_words(query)]
    recent = any(w in RECENCY for w in raw_words(query))
    ranked = []
    for entry in entries:
        fields = all_fields[entry['id']]
        scope = entry.get('scope_ko')  # optional: the question must mention one of these (e.g. 경기 for gg.*)
        if scope and not any(term.lower() in word for term in scope for word in scope_words):
            ranked.append((0.0, entry['id'], True))
            continue
        total = 0.0
        covered = 0
        topic_hit = False
        class_match = pattern_hit(query, entry)
        for word in dict.fromkeys(words):
            best, kw_title = word_credit(word, fields)
            total += weights[word] * best
            if word in domain and kw_title > 0:
                covered += 1
            if word in domain and word not in WEAK and best > 0:
                topic_hit = True
        # the recency boost only breaks ties between commands that cover every topic word of the question
        topics = [w for w in domain if w not in WEAK]
        covers_all_topics = bool(topics) and all(word_credit(w, fields)[0] > 0 for w in topics)
        query_set = set(words)
        # a near-copy of a stored question (places included) is the strongest signal
        overlap = max((len(query_set & set(q)) / max(len(query_set), len(q), 1) for q in fields['q']), default=0.0)
        if strict and domain and not topic_hit and overlap < 0.6 and not class_match:
            total = 0.0  # only a place name or generic nouns matched: no real topic overlap
        if class_match:
            # A declared class pattern is the strongest evidence the command owns the question;
            # the boost is fixed so a class match beats keyword overlap without erasing a
            # competing command that also matched the class.
            total += PATTERN_BOOST
        if total > 0 and domain:
            total += 1.5 * covered / len(domain)
            total += 6.0 * overlap * overlap
            if recent and covers_all_topics and any(word in LATEST_TERMS for group in fields['kw'] for word in group):
                total += RECENCY_BOOST
        ranked.append((round(total, 4), entry['id'], entry['status'] != 'works'))
    ranked.sort(key=lambda r: (-r[0], r[2], r[1]))
    return [(score, ident) for score, ident, _ in ranked]
