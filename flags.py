"""Country name -> flag emoji."""
import re

_A2 = {'aruba': 'AW', 'afghanistan': 'AF', 'angola': 'AO', 'albania': 'AL', 'andorra': 'AD', 'uae': 'AE', 'argentina': 'AR', 'armenia': 'AM', 'antigua  barbuda': 'AG', 'australia': 'AU', 'austria': 'AT', 'azerbaijan': 'AZ', 'burundi': 'BI', 'belgium': 'BE', 'benin': 'BJ', 'burkina faso': 'BF', 'bangladesh': 'BD', 'bulgaria': 'BG', 'bahrain': 'BH', 'bahamas': 'BS', 'bosnia': 'BA', 'belarus': 'BY', 'belize': 'BZ', 'bolivia': 'BO', 'brazil': 'BR', 'barbados': 'BB', 'brunei': 'BN', 'bhutan': 'BT', 'botswana': 'BW', 'central african rep': 'CF', 'canada': 'CA', 'switzerland': 'CH', 'chile': 'CL', 'ivory coast': 'CI', 'cameroon': 'CM', 'dr congo': 'CD', 'congo': 'CG', 'colombia': 'CO', 'comoros': 'KM', 'cape verde': 'CV', 'costa rica': 'CR', 'cuba': 'CU', 'cyprus': 'CY', 'czech republic': 'CZ', 'germany': 'DE', 'djibouti': 'DJ', 'dominica': 'DM', 'denmark': 'DK', 'dominican rep': 'DO', 'algeria': 'DZ', 'ecuador': 'EC', 'egypt': 'EG', 'eritrea': 'ER', 'spain': 'ES', 'estonia': 'EE', 'ethiopia': 'ET', 'finland': 'FI', 'fiji': 'FJ', 'france': 'FR', 'micronesia': 'FM', 'gabon': 'GA', 'united kingdom': 'GB', 'georgia': 'GE', 'ghana': 'GH', 'gibraltar': 'GI', 'guinea': 'GN', 'guadeloupe': 'GP', 'gambia': 'GM', 'guineabissau': 'GW', 'equatorial guinea': 'GQ', 'greece': 'GR', 'grenada': 'GD', 'guatemala': 'GT', 'french guiana': 'GF', 'guam': 'GU', 'guyana': 'GY', 'hong kong': 'HK', 'honduras': 'HN', 'croatia': 'HR', 'haiti': 'HT', 'hungary': 'HU', 'indonesia': 'ID', 'isle of man': 'IM', 'india': 'IN', 'ireland': 'IE', 'iran': 'IR', 'iraq': 'IQ', 'iceland': 'IS', 'israel': 'IL', 'italy': 'IT', 'jamaica': 'JM', 'jordan': 'JO', 'japan': 'JP', 'kazakhstan': 'KZ', 'kenya': 'KE', 'kyrgyzstan': 'KG', 'cambodia': 'KH', 'kiribati': 'KI', 'saint kitts': 'KN', 'south korea': 'KR', 'kuwait': 'KW', 'laos': 'LA', 'lebanon': 'LB', 'liberia': 'LR', 'libya': 'LY', 'saint lucia': 'LC', 'liechtenstein': 'LI', 'sri lanka': 'LK', 'lesotho': 'LS', 'lithuania': 'LT', 'luxembourg': 'LU', 'latvia': 'LV', 'macau': 'MO', 'morocco': 'MA', 'monaco': 'MC', 'moldova': 'MD', 'madagascar': 'MG', 'maldives': 'MV', 'mexico': 'MX', 'marshall islands': 'MH', 'north macedonia': 'MK', 'mali': 'ML', 'malta': 'MT', 'myanmar': 'MM', 'montenegro': 'ME', 'mongolia': 'MN', 'n mariana isl': 'MP', 'mozambique': 'MZ', 'mauritania': 'MR', 'martinique': 'MQ', 'mauritius': 'MU', 'malawi': 'MW', 'malaysia': 'MY', 'namibia': 'NA', 'niger': 'NE', 'nigeria': 'NG', 'nicaragua': 'NI', 'netherlands': 'NL', 'norway': 'NO', 'nepal': 'NP', 'nauru': 'NR', 'new zealand': 'NZ', 'oman': 'OM', 'pakistan': 'PK', 'panama': 'PA', 'peru': 'PE', 'philippines': 'PH', 'palau': 'PW', 'papua new guinea': 'PG', 'poland': 'PL', 'puerto rico': 'PR', 'north korea': 'KP', 'portugal': 'PT', 'paraguay': 'PY', 'palestine': 'PS', 'qatar': 'QA', 'reunion': 'RE', 'romania': 'RO', 'russia': 'RU', 'rwanda': 'RW', 'saudi arabia': 'SA', 'sudan': 'SD', 'senegal': 'SN', 'singapore': 'SG', 'solomon islands': 'SB', 'sierra leone': 'SL', 'el salvador': 'SV', 'san marino': 'SM', 'somalia': 'SO', 'serbia': 'RS', 'south sudan': 'SS', 'sao tome': 'ST', 'suriname': 'SR', 'slovakia': 'SK', 'slovenia': 'SI', 'sweden': 'SE', 'eswatini': 'SZ', 'seychelles': 'SC', 'syria': 'SY', 'chad': 'TD', 'togo': 'TG', 'thailand': 'TH', 'tajikistan': 'TJ', 'turkmenistan': 'TM', 'timorleste': 'TL', 'tonga': 'TO', 'trinidad  tobago': 'TT', 'tunisia': 'TN', 'turkey': 'TR', 'tuvalu': 'TV', 'taiwan': 'TW', 'tanzania': 'TZ', 'uganda': 'UG', 'ukraine': 'UA', 'uruguay': 'UY', 'usa': 'US', 'uzbekistan': 'UZ', 'vatican city': 'VA', 'st vincent  grenadines': 'VC', 'venezuela': 'VE', 'vietnam': 'VN', 'vanuatu': 'VU', 'samoa': 'WS', 'kosovo': 'XK', 'yemen': 'YE', 'south africa': 'ZA', 'zambia': 'ZM', 'zimbabwe': 'ZW', 'united states': 'US', 'united states virtual': 'US', 'uk': 'GB', 'england': 'GB', 'korea': 'KR', 'cote divoire': 'CI', 'united arab emirates': 'AE', 'czechia': 'CZ', 'burma': 'MM', 'east timor': 'TL', 'macedonia': 'MK', 'china': 'CN', 'greenland': 'GL', 'french polynesia': 'PF', 'mayotte': 'YT', 'new caledonia': 'NC', 'guernsey': 'GG', 'curacao': 'CW', 'turks and caicos': 'TC', 'cayman islands': 'KY', 'us virgin islands': 'VI', 'british virgin islands': 'VG', 'bermuda': 'BM', 'anguilla': 'AI', 'sint maarten': 'SX', 'caribbean netherlands': 'BQ'}


def _norm(s):
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower()).strip()


def _emoji(a2):
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in a2.upper())


_CODE_TO_NAME = {}
for _name_k, _code_v in _A2.items():
    if _code_v not in _CODE_TO_NAME:
        _CODE_TO_NAME[_code_v] = _name_k.title()
_CODE_TO_NAME.update({"US": "USA", "GB": "United Kingdom", "AE": "UAE", "KR": "South Korea", "KP": "North Korea", "RU": "Russia", "IN": "India", "ID": "Indonesia", "TC": "Turks & Caicos", "VI": "US Virgin Islands", "VG": "British Virgin Islands"})

def country_name_for(code_or_name):
    raw = str(code_or_name or "").strip()
    if len(raw) == 2 and raw.upper() in _CODE_TO_NAME:
        return _CODE_TO_NAME[raw.upper()]
    return raw or "Other"

def flag_for(name):
    raw = str(name or "").strip()
    if len(raw) == 2 and raw.isalpha():
        return _emoji(raw.upper())
    n = _norm(raw)
    a2 = _A2.get(n) or _A2.get(n.replace(" virtual", ""))
    return _emoji(a2) if a2 else "\U0001F30D"


_FLAG_RX = re.compile("[\U0001F1E6-\U0001F1FF]{2}")


def strip_flags(text):
    return _FLAG_RX.sub("", str(text or "")).strip()
