"""Build the book library from three vetted lists.

A book enters through builder/data/book_authors.tsv (an author's books, whole), builder/data/book_picks.tsv
(single titles chosen by hand) or builder/data/book_publishers.tsv (the catalog of a Catholic publisher).
Records come from Open Library. The hand-kept lists always rank ahead of the catalogs.
Run by hand when the lists change:  python3 builder/books.py   (the first run takes a while, it is polite to the API)
Writes builder/data/library.json. The site build reads that file and never calls the API itself.
"""
import difflib
import hashlib
import itertools
import json
import math
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

D = Path(__file__).parent / "data"
CACHE = Path("/tmp/olcache")
CACHE.mkdir(exist_ok=True)
UA = {"User-Agent": "koinonia-site-build/1.0 (book library)"}
FIELDS = "key,title,author_name,author_key,first_publish_year,cover_i,edition_count,readinglog_count,language"
WORK_FIELDS = FIELDS + ",subject,publisher"
SMALL = {"a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "from", "by", "of", "in", "with", "as", "is"}
FOREIGN = {"el", "los", "las", "del", "le", "les", "des", "du", "une", "et", "der", "die", "das", "und", "il", "di", "della", "dello",
           "em", "para", "por", "con", "sin", "sobre", "dios", "dieu", "gott", "amour", "vida", "y", "zur", "zum", "im", "ein", "eine",
           "nella", "nel", "gli", "het", "een", "wiara", "nie", "jest", "aux", "sur", "dans", "pour", "avec", "mit", "von", "vom", "uber",
           "dalla", "sulla", "che", "nos", "na", "ao", "da", "do", "dos", "das", "um", "uma", "la", "lo", "al", "un", "una", "o", "e", "en", "de"}
STRONG_FOREIGN = {"para", "por", "sobre", "dios", "vida", "hechos", "los", "las", "del", "und", "der", "das", "les", "des", "du", "et",
                  "della", "nella", "gli", "het", "een", "zur", "zum", "mit", "von", "pour", "avec", "dans", "sur", "aux", "uma", "dos", "adentro"}
CORPORATE = re.compile(r"press|institute|teen|publish|ministr|staff|society|conference|church|books", re.I)
JUNK = re.compile(r"study guide|workbook|leader'?s? (guide|kit)|participant|\bjournal\b(?! of a soul)|planner|calendar|\bdvd\b|\bcd\b|audio|"
                  r"box(ed)? set|bundle|\bpack\b|sampler|magazine|quarterly|catalog|coloring|spanish edition|large print|\bset\b|"
                  r"teacher'?s? (manual|edition)|answer key|student (book|edition|workbook)|facilitator|\bvol(ume)?\.? ?\d|\bno\. ?\d|"
                  r"selections from|excerpts|\bposter\b|bookmark|pamphlet|\[sound|\[video|homil(y|ies) for|grade \d|encyclop|"
                  r"\bvolume [ivx]+\b|(advent|lent)[a-z ]* \d{4}|reflections \d{4}|reflections english|companion, vol|recipes|\bgift\b", re.I)
# Open Library sometimes files two people of the same name under one author record. A work by an
# author taken whole must look like a religious book, by its subjects, its title or its publisher.
REL = re.compile(r"cathol|christ|relig|spiritual|theolog|bibl|pray|\bgod\b|jesus|church|saint|faith|devotion|sacrament|liturg|gospel|"
                 r"rosary|\bmary\b|marian|pope|papal|vatican|monas|mystic|apologetic|doctrin|eucharist|\blent\b|advent|ethic|philosoph|"
                 r"\bmoral|virtue|\bsoul\b|holy|heaven|angel|\bsin\b|convert|conversion|aquinas|augustin", re.I)
PUBS = re.compile(r"ignatius|ascension|sophia institute|our sunday visitor|\bosv\b|ave maria|word on fire|emmaus|servant|catholic|"
                  r"tan books|scepter|pauline|paulist|liturgical press|loyola|franciscan|anthony messenger|marian press|\bimage\b|"
                  r"doubleday|crossroad|eerdmans|baker|brazos|notre dame|augustine|cluny|sapientia|ewtn|beacon pub|harperone|"
                  r"zondervan|intervarsity|\bivp\b|wipf|t ?& ?t clark|orbis|new city|alba house|magnificat|hillenbrand|basilica|"
                  r"en route|sheed|herder|steubenville|lighthouse|liguori|twenty-third|pflaum|life ?teen|christian|plough|regnery", re.I)


def plain(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c)).lower()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", plain(s)).strip("-")


def norm_title(t):
    t = plain(re.split(r"[:;(\[/]| - ", t or "")[0]).replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"^(the|a|an) ", "", re.sub(r"\s+", " ", t).strip())


def nice_title(t):
    t = re.sub(r"\s+", " ", re.sub(r"\s*/.*$|\s*\((spanish|large|revised|second|2nd|new|\d{4} ed)[^)]*\)\s*$", "", t or "", flags=re.I)).strip(" .:")
    t = re.sub(r"^(.*), (the|a|an)$", lambda m: m.group(2).title() + " " + m.group(1), t, flags=re.I)
    out = []
    for n, w in enumerate(t.split(" ")):
        first = n == 0 or out[-1].endswith(":")
        out.append(w if (w.lower() in SMALL and not first) else (w[:1].upper() + w[1:]))
    return " ".join(out)


def get(url, name):
    f = CACHE / (slug(name)[:120] + ".json")
    if f.exists():
        return json.loads(f.read_text())
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=45) as r:
                d = json.load(r)
            f.write_text(json.dumps(d))
            time.sleep(0.75)
            return d
        except Exception as e:  # noqa: BLE001
            time.sleep(4 + attempt * 6)
            err = e
    print("  FAILED", name, repr(err)[:90], flush=True)
    return {"docs": []}


def search(params, name):
    return get("https://openlibrary.org/search.json?" + urllib.parse.urlencode(params), name).get("docs", [])


def rows(name):
    for line in (D / name).read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            yield [c.strip() for c in line.split("|")]


def last(name):
    return plain(re.sub(r"\b(jr|sr|ii|iii)\.?$", "", name.strip(), flags=re.I).split()[-1])


def english(doc):
    langs = doc.get("language")
    t = doc.get("title") or ""
    if set(re.findall(r"[a-z]+", plain(t))) & STRONG_FOREIGN:
        return False
    if langs:
        return "eng" in langs
    if plain(t) != t.lower():
        return False
    return not (set(re.findall(r"[a-z]+", t.lower())) & (FOREIGN - {"a", "o", "e", "en", "de", "la", "da", "do", "un"}))


def score(doc, tier, pick):
    # how widely a book is logged counts, but only so far: a Catholic site should not open on the most famous novels in English
    y = doc.get("first_publish_year") or 0
    s = min(3 * math.log1p(doc.get("readinglog_count") or 0), 10) + min(2 * math.log1p(doc.get("edition_count") or 0), 4)
    s += 4 if doc.get("cover_i") else 0
    s += 5 if tier == "now" else 0
    s += (2 if y >= 2015 else 0) + (1 if y >= 2021 else 0)
    s += 5 if pick else 0
    s -= 6 if tier == "fan" else 0
    return round(s, 1)


def religious(doc):
    return bool(REL.search(" ".join(doc.get("subject") or []) + " " + (doc.get("title") or "")) or PUBS.search(" ".join(doc.get("publisher") or [])))


def shown_as(display, name, doc):
    # a book written with someone else says so
    names = doc.get("author_name") or []
    others = [a for a in names if last(a) != last(name) and last(name) not in plain(a)]
    if len(names) == 2 and len(others) == 1 and not CORPORATE.search(others[0]) and not NOT_A_PERSON.search(others[0]):
        other = clean_name(straight(others[0]))
        if other and difflib.SequenceMatcher(None, last(other), last(name)).ratio() < 0.8:   # not the same person misspelled
            return f"{display} and {other}"
    return display


def record(doc, display, shelf, tier, pick):
    return {"i": doc["key"].split("/")[-1], "t": nice_title(doc.get("title")), "a": display, "k": slug(display), "y": doc.get("first_publish_year") or 0,
            "c": doc.get("cover_i") or 0, "s": shelf, "n": 1 if tier == "now" else 0, "r": "f" if tier == "fan" else "",
            "p": round(score(doc, tier, pick) - (3 if shelf in ("FI", "KD") else 0), 1)}


# ---- publisher catalogs -------------------------------------------------------------------------------------------
# A catalog is broad, so it gets stricter checks than the hand lists: the publisher must really be on the record, the
# author must be a person, the book must look like a Christian book and be findable (a cover, a recent date or readers),
# and it must not be on the private skip list. That list is kept as hashes, like the feed skip list in build.py.
# To add a name: lower-case words, sorted, joined by spaces, hashed with the salt. A title: "t:" + norm_title(title).
SKIP_SALT = "koinonia-books-skip-v1:"
SKIP_NAMES = {
    "0078587e98c634369b4c1578", "0115eee6a8758f15d4a95b3a", "0300bc1dc02d5b0c1f386ede", "07b32fd30a9edceaf75ed06b", "09616c1e9eef1136871c93fb",
    "0b4e442ac99aef44b3300890", "0c14b72a17e853c4d1b9956f", "0d98e04e94cb110dbbc11811", "124bb3455025468f30e3e4a3", "13c421dadbabb9e0886e5bb3",
    "184ec9bcbc1a236d83a8aaec", "1b03ccbfc5c3b97e1a57a9ea", "1b3632cfb8214e34fcecd938", "1b3c452545348a9e34930665", "1bc4618cf6768316d7fdf44d",
    "1d4bb401a8b8c48c50ba9e2b", "1e06ff061e770d63841d3de9", "2279efbb53ab7cabc8cc4886", "23f5900f554926f74713b9b1", "25179f096afea25adefe5d3c",
    "253d8b71f629e3f18f8aa4a6", "261885270ecdb7c1b13509e3", "2625d372469aba0cb897339b", "2643ba19d459f882584fec1c", "27413f4dd16780857d2a4b01",
    "27e4995290c773967116b12f", "2999630010d3378077f5cb4c", "2fbf78d971dd1c6d5407db0f", "30878131b3ee1b7d15618b2d", "33a95b819a6239fa4d3b4950",
    "33ca3843940f73c8af237e06", "34ac6b603bfc55b2a58fe769", "36a3dca920187abeba7d0cd7", "37c5de6bb8d31cfaa18d782c", "3aefe265955dc3027e9671ba",
    "3c57191cf94f0f4895b6659d", "3d3af2073680bad1ad1f0403", "3d3df771140e4a4e74812e63", "3d69fb4978cf52fd3916ff90", "3d98df143cad1bade46af902",
    "3f61b3919798be330feb8025", "3fcea9e12f7032d1785dd14b", "423562506bed9f9155cd2259", "42f09978beb60454b03cba5d", "43ddc9eb08bee7732f52177d",
    "45842e39f9af229e656b2c00", "48ae38444f052ca25968805d", "4df63e3e038c6f35b1c9f22f", "4f8925bb96a221e6a923961b", "4fc87de92b51988ba1ddd42a",
    "54734685f05238929e9cd013", "552155f7b90304443631cf8b", "55d1ef991da15a922d424afd", "5609de6f36aa8a902cd9fa5d", "57123e692c7421225f89e7e2",
    "58f73d6fec6de6352f2cc452", "5ace4d9321a4d93225731dde", "5d910ea1fe17cc6162236f16", "5df0b2416c47fcb4addc683c", "60c596cf595c857c6bf185e0",
    "6be1d347b0fb827099f8c544", "6dec6f7d61083d7711e458f3", "6e9578e4f136d2f889368876", "6f0da44f91308eaab102c050", "725d279a3557f90d2ca01ba4",
    "73d0bb9f67defc9dd1f9b1c3", "795331163776fd8430311fed", "79fc939083de3eee91b5d1e8", "7ba1bf9c4ba610c790c52386", "7bdd662c232d6d6268282587",
    "7c8c83d279e5039238a8da9d", "7e6662db7b6c04a6cb587524", "80f9607c223ed06cab7a01cf", "830ad5b0c6d09b8edda4f711", "83afa30135efb585dfcb5732",
    "83f80974a5ba09be89049789", "854febe53217378498194a62", "876a047ad2b9296395762712", "8829a80a1414cbb3f7b55418", "8abd68ced170e58f7b5d54df",
    "8cb85f040df4f2be002d6c3a", "8d03e48f3ebc7ba7fc1352d1", "8d9bfebffe770d51b3cb16e9", "8fe4d07a14c87ca52dd7e4e4", "903429aad82ba201380244fa",
    "929092383ace943c842384f0", "95a99387a59f339c55855de7", "9ae845e67a3d9a747cfa74c1", "9c7ec0c8795ab146f948bf71", "9cb2593efa1ef36bb4d48c00",
    "9e087e9accc5c00f86176531", "a36167568022b073ab8b091d", "a3ff7baf2cbbaeb74fe189a1", "a9c38eac0b89233b670dbb9c", "a9f49bc499b82f435dd3630a",
    "ac5ad5d61660cd8eef6dde10", "af8b40c1d93fe906950933a8", "b0272e5500e0c2081f0106b9", "b218db31e4d3b839261d238d", "b28e7b9098ad6a0aae37b437",
    "b2bf6110137a1d16db888d54", "b2c7180043cbd4b4c1ad711f", "b3d47dab54f80ba175a158f4", "b4cba4562e420f844ece4c50", "b55f9c9d4a7e92b9e3cd5cd1",
    "b5a2c786f1fc04ae714ebbca", "b7e4bb33e4b2d3114a4d8741", "bc21e4201c8dc5f7c8382dc7", "bcd7b732d6dbe31874288192", "c3670f8b763066c0ee62aab2",
    "c6c82e0a0ea96b49de0fe241", "c8697c6793bdf433926fd93b", "c9a185dc66ffab8a5807074f", "ca5883b5ebb1d126d6570169", "cc5ff2e111e60668a8587836",
    "cd5caec58ce5d386e6da4bfb", "cea5a0732346675c1ddefb4d", "d3aa035fe7df98a997267fe8", "d456664895ab3f7ea90c7cd6", "d582e86c9cc81d6b73d66a61",
    "d5f8a7e983dff034d240da45", "d73c5777b9075e1ee0ff6fda", "dabff3cb1f459ac194731611", "db7628b223f7208d6255c3a5", "dc716ba5b6e8b3824d8382fd",
    "dd67b96336b14f782d4f2fdf", "dd6b031e6ba8897dec64b36c", "e32aa02ad45bd1bf4dabc511", "e3a06510e0169b8354d2cce9", "e76e820f1530eee8a6d45edb",
    "e88febd49459e8acf4c2f93f", "ebfb9d4869944a2295c8db5e", "ec2bc1bbae582292f0a658b7", "ed6705118257d4fe19db42b5", "ef9a38dbebcc1400eb59aa02",
    "f0df35e62e137515ea0464e4", "f270c4efa7bdc4c3aebf9243", "f40f90871381d479bd956383", "f4b5641d2d1d0d3e17883a22", "f7ba727b9a74ea4fad171bee",
    "f9f45b24f4c8362d83d74097", "fcdf58dc60b045675b7d9924", "fd77ebfb9a1b85b2c5c97122", "ff0e60c041d7019ad2fad076",
}
SKIP_TITLES = {
    "14a2408daf2f3a2a940d1d41", "3af55d740c3963d74a6a60da", "44cd70002fc5b34bdc71afd3", "65b982e89f8a2b0d4090b991", "6785e54b44dc080c0ab067b9",
    "6ab5a7e837afe6cb6ce2543a", "77f1f538ede348b4f966ae64", "7f86e206c0de56f6bc028b9e", "83f4e4e6fa9a1b0d319f2b90", "8c83367b057ec134f4fff63b",
    "aa986bb56c17a761bbf627e2", "c51004394df614e57e03b2ca", "cc86d45f98f98ca475b92f85", "de20a6a63a72cbc322f7ce37", "f1c8106553318c33b49c4a86",
    "f2cf0f51ef0cacc1e567bfb0", "f4e6e50110305797af5a8634",
}
NOT_A_PERSON = re.compile(r"press\b|institute|publish|publication|ministr|\bstaff\b|society|conference|\bchurch\b|\bbooks\b|daughters of|"
                          r"council|congregation|committee|commission|sisters of|monks of|community|association|university|college|"
                          r"diocese|bishops|\bgroup\b|\binc\b|\bmedia\b|editors|various|anonymous|unknown|foundation|apostolate|\babbey\b|"
                          r"redemptorist|vatican|\bcatholic\b|\bnuns\b|monastery|\bteam\b|\bcompany\b|\bcorp|\bltd\b|magnificat|scripture study|^bible$|^anonymous|^unknown|^n/?a$|confraternity|apostleship|^biblica$|task force|"
                          r"^(foreword|introduction|preface|afterword|commentary|notes|translated|presented)\b|program|congress|universidad|"
                          r"convegno|symposium|facultad|\bnational\b|\bboard\b|editorial|;", re.I)
CATALOG_JUNK = re.compile(r"missal|lectionary|hymnal|sacramentary|breviary|sunday readings|homily helps|bulletin|catechist'?s? (guide|manual)|"
                          r"curriculum|parish (kit|resource)|program director|lesson plan|clip ?art|word search|puzzle|activity book|sticker|"
                          r"flash ?cards|study set|scripture study|\b20[0-2]\d\b|\byear [abc]\b|\bcycle [abc]\b|\bbook of (blessings|gospels)\b|"
                          r"\brite of\b|order of (mass|christian)|director'?s? (guide|manual)|handbook for (lectors|catechists|ministers)|"
                          r"test bank|review questions|\bmath\b|cookbook|\bgrammar\b|\bsoftware\b|dictionary|\balgebra\b|proceedings|"
                          r"\bannual\b|almanac|directory|bibliograph|\bindex\b|\bpart (\d|[ivx]+)\b|\bbooks? \d|\b(tome|band|livre) \d|^catechism of the catholic church|"
                          r"^(novels|works|selected (works|writings)|complete works|collected works|selections)\b|\([^)]*$|\b\d$|^\d+\. ", re.I)
ELSEWHERE = {"il", "les", "des", "el", "los", "las", "der", "und", "das", "zur", "zum", "une", "aux", "dans", "pour", "avec", "nel", "nella", "gli",
             "che", "het", "een", "por", "sobre", "dios", "dieu", "gott", "vida", "amour", "uber", "mit", "vom", "dalla", "sulla", "dos", "uma",
             "nach", "auf", "ist", "sind", "sont", "qui", "nous", "notre", "votre", "vous", "cette", "dio", "gesu", "chiesa", "kirche", "eglise",
             "iglesia", "como", "hacia", "desde", "entre", "hasta", "wie", "wir", "nicht", "oder", "aber", "bei", "ein", "eine", "einer",
             "dem", "aus", "durch", "gegen", "ohne", "unter", "zwischen", "hechos", "adentro", "para", "et", "sur", "alabado", "seas", "vie", "foi", "ame", "coeur", "esprit", "histoire", "petit", "petite", "chemin",
             "jours", "homme", "monde", "paix", "croix", "nuestro", "nuestra", "senor", "oracion", "espiritual", "alma", "corazon", "mundo",
             "hombre", "mujer", "amor", "libro", "historia", "obras", "cartas", "cuore", "storia", "nostro", "preghiera", "uomo", "mio",
             "leben", "liebe", "glaube", "geist", "herz", "welt", "mensch", "heilige", "jesu", "santo", "vangelo", "evangelio", "moradas", "del", "du", "le", "la",
             "en", "y", "al", "lo", "della", "di", "von", "de"}
COMMON = {"the", "of", "and", "to", "for", "with", "my", "your", "our", "how", "why", "what", "who", "when", "his", "her", "its", "from", "by",
          "be", "you", "it", "not", "all", "this", "that", "god", "life", "love", "faith", "church", "saints", "prayer", "catholic", "holy",
          "mary", "book", "story", "way", "world", "heart"}
PAPAL = {"laudato si", "fratelli tutti", "evangelii gaudium", "amoris laetitia", "gaudete et exsultate", "lumen fidei", "christus vivit",
         "querida amazonia", "laudate deum", "dilexit nos", "dilexi te", "magnifica humanitas", "misericordiae vultus", "patris corde",
         "desiderio desideravi", "spe salvi", "deus caritas est", "caritas in veritate", "sacramentum caritatis", "verbum domini",
         "redemptor hominis", "dives in misericordia", "laborem exercens", "familiaris consortio", "salvifici doloris", "redemptoris mater",
         "sollicitudo rei socialis", "mulieris dignitatem", "christifideles laici", "redemptoris custos", "redemptoris missio",
         "centesimus annus", "pastores dabo vobis", "veritatis splendor", "evangelium vitae", "ut unum sint", "tertio millennio adveniente",
         "fides et ratio", "novo millennio ineunte", "ecclesia de eucharistia", "rosarium virginis mariae", "dominum et vivificantem",
         "vita consecrata", "dies domini", "humanae vitae", "populorum progressio", "evangelii nuntiandi", "ecclesiam suam", "mysterium fidei",
         "pacem in terris", "mater et magistra", "humani generis", "mystici corporis", "mediator dei", "divino afflante spiritu",
         "rerum novarum", "quadragesimo anno", "casti connubii", "aeterni patris", "providentissimus deus"}
PARTICLES = {"de", "la", "le", "du", "del", "della", "di", "von", "al", "en", "y", "lo"}   # also found inside names, so one alone proves nothing
POPES = re.compile(r"^(francis|john paul i{1,2}|benedict xvi|paul vi|pius x|pius xi{1,2}|leo xi{1,2}i|leo xiv|john xxiii)$")
TITLE_WORDS = {"saint", "st", "ste", "pope", "blessed", "bl", "venerable", "ven", "fr", "father", "rev", "reverend", "bishop", "archbishop", "cardinal",
               "sister", "sr", "mother", "dr", "msgr", "monsignor", "brother", "br", "dom", "abbot", "deacon", "sir", "sj", "op", "osb", "ofm", "ocd",
               "ocso", "cfr", "lc", "mic", "csc", "cssr", "osf", "jr", "phd", "std", "servant", "holiness"}
MONONYMS = {"origen", "tertullian", "boethius", "demi", "conchita", "brunor", "aethelwold", "athanasius", "augustine", "jerome", "cassian",
            "bonaventure", "anselm", "lactantius", "egeria", "hildegard", "suger", "palladius", "theodoret", "eusebius", "irenaeus", "cyprian",
            "ambrose", "novatian", "prudentius", "salvian", "orosius", "fulgentius"}
# a bare first name that could be several people: the record must say which
AMBIGUOUS = {"francis": r"\bpope\b", "teresa": r"\bmother\b|calcutta", "benedict": r"saint|\bst\b|abbot|monte|nursia", "john": r"^$", "joseph": r"^$",
             "mary": r"^$", "thomas": r"^$", "paul": r"^$", "peter": r"^$"}
# one person, several spellings: the form to show
CANON = {"christoph schoenborn": "Cardinal Christoph Schönborn", "christoph schonborn": "Cardinal Christoph Schönborn",
         "christoph von schonborn": "Cardinal Christoph Schönborn", "christoph schonborn von": "Cardinal Christoph Schönborn",
         "gregory": "St. Gregory the Great", "gregory i": "St. Gregory the Great", "gregory the great": "St. Gregory the Great", "hildegard": "St. Hildegard of Bingen",
         "ephraem syrus": "St. Ephrem the Syrian", "maximus confessor": "St. Maximus the Confessor", "marini piero": "Archbishop Piero Marini",
         "leo": "St. Leo the Great", "raymond edward brown": "Raymond E. Brown", "pio of pietrelcina": "St. Pio of Pietrelcina",
         "donald wuerl": "Cardinal Donald Wuerl", "george pell": "Cardinal George Pell", "george william rutler": "George W. Rutler",
         "gerhard ludwig muller": "Cardinal Gerhard Müller", "gerhard muller": "Cardinal Gerhard Müller", "raymond burke": "Cardinal Raymond Burke",
         "raymond leo burke": "Cardinal Raymond Burke", "walter kasper": "Cardinal Walter Kasper", "basil pennington": "M. Basil Pennington",
         "harold burke sivers": "Deacon Harold Burke-Sivers", "mara ruiz scaperlanda": "María Ruiz Scaperlanda",
         "maria ruiz scaperlanda": "María Ruiz Scaperlanda", "francis arinze": "Cardinal Francis Arinze",
         "john francis noll": "Archbishop John Francis Noll", "m angelica": "Mother Angelica", "angelica": "Mother Angelica",
         "cavins emily christmyer sarah": "Sarah Christmyer and Emily Cavins",
         "john xxiii": "Pope John XXIII", "paul vi": "Pope Paul VI", "pius xii": "Pope Pius XII", "leo xiii": "Pope Leo XIII",
         "leo xiv": "Pope Leo XIV", "pius xi": "Pope Pius XI", "pius x": "Pope Pius X"}
ORDERS = re.compile(r",? \b(O\. ?P|S\. ?J|O\. ?S\. ?B|O\. ?F\. ?M( ?Cap| ?Conv)?|O\. ?C\. ?D|O\. ?Carm|C\. ?S\. ?C|O\. ?C\. ?S\. ?O|C\. ?Ss\. ?R|"
                    r"F\. ?S\. ?P|S\. ?D\. ?B|M\. ?I\. ?C|L\. ?C|O\. ?Praem|C\. ?F\. ?R|S\. ?T\. ?D|Ph\. ?D)\b\.?", re.I)
ALIASES = {"jose maria escriva de balaguer": "Josemaría Escrivá", "emeritus benedict": "Pope Benedict XVI", "emeritus benedict xvi": "Pope Benedict XVI",
           "benedict of monte cassino": "Benedict", "benedict of nursia": "Benedict", "athanasius of alexandria": "Athanasius", "francis i": "Pope Francis",
           "avery robert dulles": "Avery Dulles", "teresa of jesus": "Teresa of Avila", "francis of rome": "Pope Francis", "gilbert keith chesterton": "G. K. Chesterton", "gilbert chesterton": "G. K. Chesterton", "augustine of hippo": "Augustine",
           "aurelius augustinus": "Augustine", "fulton john sheen": "Fulton J. Sheen", "jorge mario bergoglio": "Pope Francis",
           "josemaria escriva de balaguer": "Josemaría Escrivá", "alphonsus de liguori": "Alfonso Maria de' Liguori",
           "alphonsus maria de liguori": "Alfonso Maria de' Liguori", "maria faustina kowalska": "Faustina Kowalska",
           "teresa benedicta of the cross": "Edith Stein", "louis de montfort": "Louis-Marie Grignion de Montfort",
           "therese of the child jesus": "Thérèse de Lisieux", "clive staples lewis": "C. S. Lewis", "john ronald reuel tolkien": "J. R. R. Tolkien",
           "john henry newman": "John Henry Newman", "teresa of calcutta": "Mother Teresa", "francois mauriac": "François Mauriac",
           "karol wojtyla": "Karol Wojtyła", "robert sarah": "Robert Sarah", "henri de lubac": "Henri de Lubac"}
CHRISTIAN = re.compile(r"cathol|christ|jesus|church|\\bsaints?\\b|\\bbibl|gospel|\\bpray|sacrament|theolog|spiritual|monas|\\bpopes?\\b|papal|papacy|"
                       r"\\bmary\\b|liturg|mystic|\\bgod\\b|faith|devotion|meditation|doctrin|apologet|rosary|eucharist|\\bmass\\b|priest|"
                       r"clergy|\\bnuns?\\b|convert|sermon|homil|psalm|apostle|vatican|ecumen|heaven|angels?\\b|\\bsin\\b|\\bgrace\\b|"
                       r"redemption|salvation|trinity|creed|catech|pilgrim|missionar|martyr|aquinas|augustin|scholastic|\\blent\\b|advent|"
                       r"easter|christmas|\\bholy\\b|religio|\\bsoul\\b|virtue|natural law|bioethic|medical ethics|abortion|marriage", re.I)
OTHER_FAITHS = re.compile(r"islam|sufi|muslim|cabala|kabbal|hasid|talmud|zohar|hindu|buddh|\\bzen\\b|\\btao|shaman|new age|\\byoga\\b|qur.?an|koran|"
                          r"indians of north america|theosoph|occult|astrolog|enneagram|reiki|tarot", re.I)
OFF_TOPIC = re.compile(r"enneagram|\\bjung\\b|jungian|dreamwork|\\byoga\\b|labyrinth|reiki|tarot|astrolog|myers.briggs|inclusive language|"
                       r"goddess|feminist theolog", re.I)
SHELF_RULES = [
    ("SC", r"\bbible\b|biblical|scripture|\bgospels?\b|commentar|psalm|old testament|new testament|epistle|lectio divina|parables|apostles"),
    ("PR", r"prayer|\bpray|spiritual life|spirituality|meditation|devotion|rosary|contemplat|mystic|retreat|\blent\b|\badvent\b|holy spirit|"
           r"discernment|suffering|consolation|sermons|homil|christian life|holiness|confession|adoration|novena|healing|\bgrief\b"),
    ("LV", r"biograph|autobiograph|memoir|christian saints|\bsaints\b|hagiograph|converts|diaries|correspondence|personal narratives|interviews"),
    ("LF", r"marriage|famil|parent|sexual|\bsex\b|\bwomen\b|\bmen\b|dating|vocation|bioethic|abortion|contracept|pregnan|\bwork\b|friendship|"
           r"chastity|motherhood|fatherhood|child rearing|medical ethics|social teaching|social justice|economic|politic|\bteenagers\b|youth"),
    ("AP", r"apologetic|catechism|catechetic|doctrines|creed|\bfaith\b|atheis|evangeli|conversion|controversial literature|protestant|"
           r"ecumen|religion and science|miracles|existence of god|\btruth\b"),
    ("HI", r"church history|history of|papacy|\bpopes\b|councils?\b|reformation|crusade|inquisition|middle ages|medieval|missions|martyr|"
           r"early church|fathers of the church|\bcentury\b|civilization|persecution"),
    ("TH", r"theolog|philosoph|ethic|liturg|sacrament|eucharist|\bmass\b|christolog|trinity|mariolog|\bmary\b|\bgrace\b|eschatolog|"
           r"ecclesiolog|thomis|metaphysic|natural law|\bvirtues?\b|moral"),
]


def _h(s):
    return hashlib.sha256((SKIP_SALT + s).encode()).hexdigest()[:24]


def skip_name(names):
    # the words of a listed name, in any order: "Last, First" and a middle name make no difference
    for n in names:
        w = sorted({x for x in re.findall(r"[a-z]+", plain(n)) if len(x) > 1})[:8]
        for k in (1, 2, 3, 4):
            for combo in itertools.combinations(w, k):
                if _h(" ".join(combo)) in SKIP_NAMES:
                    return True
    return False


ABBR = (r"(?:O\.? ?F\.? ?M\.?(?: ?Cap\.?| ?Conv\.?)?|O\.? ?S\.? ?B\.?|O\.? ?P\.?|S\.? ?J\.?|O\.? ?C\.? ?D\.?|O\.? ?Carm\.?|C\.? ?S\.? ?C\.?|"
        r"O\.? ?C\.? ?S\.? ?O\.?|C\.? ?Ss\.? ?R\.?|F\.? ?S\.? ?P\.?|S\.? ?D\.? ?B\.?|M\.? ?I\.? ?C\.?|L\.? ?C\.?|O\.? ?Praem\.?|C\.? ?F\.? ?R\.?|"
        r"S\.? ?T\.? ?D\.?|S\.? ?T\.? ?L\.?|Ph\.? ?D\.?|M\.? ?D\.?|D\.? ?Min\.?|J\.? ?C\.? ?D\.?|FACS|CSFN|SDS|OSFS|O\.? ?S\.? ?F\.? ?S\.?|"
        r"O\.? ?S\.? ?F\.?|O\.? ?S\.? ?A\.?|FSP|IHM|RSM|CSJ|SND|OSU|SVD|SSJ|Jr\.?|Sr\.?|Rev\.?|Fr\.?|Father|priest|père|Dr\.?|Msgr\.?)")
ROLE = re.compile(r"^(saint|st\.?|blessed|cardinal|abbot|abbess|pope|((arch)?bishop|abbot|abbess|patriarch) of (.+))$", re.I)


def straight(n):
    """One readable form for the ways a record files a name.

    "Harvey, John F." is John F. Harvey. "Aelred of Rievaulx, Saint" is St. Aelred of Rievaulx. "Saint Ambrose, Bishop of Milan"
    is St. Ambrose of Milan. "Baker, Kenneth S.J." is Kenneth Baker. "Francis Cardinal Arinze" is Cardinal Francis Arinze.
    """
    segs, saint, place, lead = [], False, "", False
    for i, s in enumerate(x.strip(" .") for x in (n or "").split(",")):
        if i and re.match(rf"^{ABBR}(?= )", s):   # "Joseph D., Ph.D. White": the family name follows the degree
            lead = True
        s = re.sub(rf"^(?:{ABBR} )+(?=\S)", "", s) if i else s
        s = re.sub(rf"(?: {ABBR})+$", "", s).strip(" .")
        m = ROLE.match(s)
        if m:
            saint = saint or bool(re.match(r"saint|st\.?$", s, re.I))
            place = place or (m.group(4) or "")
            continue
        if not s or re.fullmatch(ABBR, s) or re.fullmatch(r"II|III|IV", s):
            continue
        if re.search(r" (saint|st)$|^saint ", s, re.I):
            s, saint = re.sub(r" (saint|st)$|^saint ", "", s, flags=re.I), True
        if segs and re.match(r"of ", s):   # "Teresa, of Avila"
            segs[0] += " " + s
            continue
        segs.append(s)
    if not segs:
        return ""
    two_people = len(segs) >= 2 and len(segs[0].split()) >= 2 and len(segs[1].split()) >= 2 and len(segs[1].split()[-1].strip(".")) > 1
    if len(segs) >= 2 and not two_people and not any(re.search(r"\d", s) for s in segs) and len(segs[0].split()) <= 3 and len(segs[1].split()) <= 4:
        name = f"{segs[0]} {segs[1]}" if lead else f"{segs[1]} {segs[0]}"
    else:
        name = segs[0]
    if place and len(name.split()) == 1:
        name = f"{name} of {place}"
    name = re.sub(r"^(.+?) (Cardinal|Archbishop|Bishop) (.+)$", r"\2 \1 \3", name)
    return ("St. " + re.sub(r"^(saint|st\.?) ", "", name, flags=re.I)) if saint else name


def skip_title(t):
    return _h("t:" + norm_title(t)) in SKIP_TITLES


def name_key(n):
    # one key for the many ways a name is written: "Fulton J. Sheen", "Fulton Sheen", "Ven. Fulton Sheen"
    n = re.sub(r"\([^)]*\)?", " ", plain(n)).replace("'", "")
    w = [x for x in re.findall(r"[a-z]+", n) if x not in TITLE_WORDS]
    if len([x for x in w if len(x) > 1]) >= 2:
        w = [x for x in w if len(x) > 1]
    return " ".join(w)


def clean_name(n):
    n = re.sub(r"^(edited|translated|compiled|selected|introduced|illustrated) (and \w+ )?by ", "", n or "", flags=re.I)
    n = re.sub(r"\s+", " ", ORDERS.sub(" ", re.sub(r"\([^)]*\)?|\b\d{4}-(\d{4})?", " ", n or ""))).strip(" .,;")
    if n == n.lower() or n == n.upper():
        n = re.sub(r"(^|[\s.\-'])([a-z])", lambda m: m.group(1) + m.group(2).upper(), n.lower())
    n = re.sub(r"^Saint ", "St. ", n)
    n = re.sub(r"\b([A-Z])\.([A-Z])\b", r"\1. \2", n)
    n = re.sub(r" - undifferentiated$| comm$| Pope$", "", n)
    n = re.sub(r" (?!(?:[IVXLC]+)\b)[A-Z]{2,5}(?= |$)", "", n)   # an order's initials: SOLT, OMI, CSP
    m = re.match(r"^(.+) (Mother|Sister|Brother|Father)$", n)
    if m:
        n = {"Mother": "Mother", "Sister": "Sr.", "Brother": "Br.", "Father": "Fr."}[m.group(2)] + " " + m.group(1)
    for _ in range(3):
        n = re.sub(r",? (D\. ?D|LL\.? ?D|S\. ?T\. ?D|Ph\.? ?D|J\. ?C\. ?D)\.?$", "", n)
    return re.sub(r"\b([A-Z])(?=\s)|\b([A-HJ-UWYZ])$", lambda m: (m.group(1) or m.group(2)) + ".", n)   # an initial keeps its full stop


def reads_english(doc, pope):
    # many records carry the title of the first edition, in whatever language that was
    t = doc.get("title") or ""
    if pope and norm_title(t) in PAPAL:
        return True
    w = set(re.findall(r"[a-z]+", plain(t)))
    hits = w & ELSEWHERE
    if (hits - PARTICLES) or len(hits & PARTICLES) >= 2:
        return False
    if (doc.get("language") or []) == ["eng"]:
        return True
    return bool(w & COMMON)


def shelf_for(doc, fallback):
    subj = [plain(s) for s in (doc.get("subject") or [])]
    text = " ; ".join(subj)
    if re.search(r"juvenile|children'?s|picture books|board books|young adult|readers \(", text) and not re.search(r"history and criticism", text):
        return "KD"
    if re.search(r"\bfiction\b|\bnovels?\b|short stories|\bpoetry\b|\bpoems\b|\bdrama\b", text) and not re.search(r"history and criticism|in literature", text):
        return "FI"
    title = plain(doc.get("title") or "")
    best, top = fallback, 0
    for code, rx in SHELF_RULES:
        n = sum(1 for s in subj if re.search(rx, s)) + (1.5 if re.search(rx, title) else 0)
        if n > top:
            best, top = code, n
    return best


def catalog(pub):
    docs, off = [], 0
    while True:
        d = get("https://openlibrary.org/search.json?" + urllib.parse.urlencode(
            {"q": f'publisher:"{pub}" AND language:eng', "fields": WORK_FIELDS, "limit": 200, "offset": off}), f"pub-{pub}-{off}")
        docs += d.get("docs", [])
        off += 200
        if off >= d.get("numFound", 0) or not d.get("docs"):
            return docs


def main():
    lib, report = [], {"authors": {}, "missed_authors": [], "missed_picks": []}
    blocked = {(norm_title(t), slug(a)) for t, a in rows("book_block.tsv")}
    weak = []

    by_id, by_title = {}, {}
    one = {"pope-benedict-xvi": "joseph-ratzinger-pope-benedict-xvi", "karol-wojtyla-pope-john-paul-ii": "pope-john-paul-ii"}

    def add(rec, override=False):
        nt, k = norm_title(rec["t"]), one.get(rec["k"], rec["k"])
        # the same title under the same first author is the same book, even where one record names a co-author
        same = [old for old in by_title.get(nt, []) if one.get(old["k"], old["k"]).startswith(k) or k.startswith(one.get(old["k"], old["k"]))]
        if rec["i"] in by_id and by_id[rec["i"]] not in same:
            same.append(by_id[rec["i"]])
        if same:
            if override:
                for old in same:
                    old.update({"t": rec["t"], "s": rec["s"], "a": rec["a"], "k": rec["k"], "r": rec["r"], "n": rec["n"],
                                "p": max(old["p"], rec["p"]), "c": old["c"] or rec["c"]})
                    by_title.setdefault(norm_title(old["t"]), []).append(old)
            return False
        by_id[rec["i"]] = rec
        by_title.setdefault(nt, []).append(rec)
        lib.append(rec)
        return True

    # 1. whole authors
    done_keys = {}
    for display, name, hint, shelf, tier, cap in rows("book_authors.tsv"):
        docs = search({"author": name, "title": hint, "fields": "author_key,author_name,title", "limit": 5}, f"resolve-{name}-{hint}")
        key = None
        for d in docs:
            for an, ak in zip(d.get("author_name") or [], d.get("author_key") or []):
                if last(an) == last(name) or last(name) in plain(an):
                    key = ak
                    break
            if key:
                break
        if not key:
            # no match on the known title: take the record that carries this exact name on the most books
            tally = {}
            for d in search({"author": name, "fields": "author_key,author_name", "limit": 40}, f"byname-{name}"):
                for an, ak in zip(d.get("author_name") or [], d.get("author_key") or []):
                    if plain(an).replace(".", "") == plain(name).replace(".", ""):
                        tally[ak] = tally.get(ak, 0) + 1
            key = max(tally, key=tally.get) if tally else None
        if not key:
            report["missed_authors"].append(display)
            print("  no author record:", display, flush=True)
            continue
        if key in done_keys:
            print("  same record as", done_keys[key], "->", display, flush=True)
            continue
        done_keys[key] = display
        works = search({"q": f"author_key:{key}", "fields": WORK_FIELDS, "limit": 300}, f"works2-{key}")
        good, titles = [], set()
        for d in works:
            t = d.get("title") or ""
            if not t or JUNK.search(t) or not english(d) or len(d.get("author_name") or []) > 3 or len(t) > 110:
                continue
            if shelf != "FI" and not religious(d):
                continue
            if any(nt_b and norm_title(t).startswith(nt_b) for nt_b, who in blocked if who == slug(display)):
                continue
            if skip_title(t):
                continue
            if shelf != "FI" and not PUBS.search(" ".join(d.get("publisher") or [])) and not re.search(
                    r"cathol|christ|relig|theolog|bibl|pray|jesus|church|saint|spiritual", " ".join(d.get("subject") or []), re.I):
                weak.append(f"{display}: {t}")
            nt = norm_title(t)
            if not nt:
                continue
            d["_s"] = score(d, tier, False)
            good.append(d)
        good.sort(key=lambda d: -d["_s"])
        kept = 0
        for rank, d in enumerate(good):
            nt = norm_title(d["title"])
            if nt in titles:
                continue
            thin = not d.get("cover_i") and not d.get("readinglog_count") and (d.get("edition_count") or 0) <= 1
            if thin and kept >= 8:
                continue
            titles.add(nt)
            if add(record(d, shown_as(display, name, d), shelf, tier, False)):
                kept += 1
            if kept >= int(cap):
                break
        report["authors"][display] = [len(works), kept]
        print(f"{display}: {len(works)} works, kept {kept}", flush=True)

    # 2. single titles
    for title, name, display, shelf, tier in rows("book_picks.tsv"):
        docs = search({"title": title, "author": name, "fields": FIELDS, "limit": 8}, f"pick-{title}-{name}")
        want = norm_title(title)
        cands = [d for d in docs if norm_title(d.get("title")) == want] or [d for d in docs if want in norm_title(d.get("title")) or norm_title(d.get("title")) in want]
        cands = [d for d in cands if d.get("title")]
        if not cands:
            short = re.split(r"[:(]", title)[0].strip()
            docs = search({"q": f'title:"{short}" {last(name)}', "fields": FIELDS, "limit": 8}, f"pick2-{title}-{name}")
            cands = [d for d in docs if d.get("title") and norm_title(d["title"]) == norm_title(short)
                     and any(last(name) in plain(a) for a in d.get("author_name") or [])]
        if not cands:
            bare = re.sub(r"^(the|a|an) ", "", re.split(r"[:(]", title)[0].strip(), flags=re.I)
            docs = search({"q": f"title:({bare}) AND author:({last(name)})", "fields": FIELDS, "limit": 8}, f"pick3-{title}-{name}")
            cands = [d for d in docs if d.get("title") and norm_title(d["title"]) == norm_title(bare)]
        if not cands:
            report["missed_picks"].append(f"{title} | {display}")
            rec = {"i": "k-" + slug(title + " " + display)[:60], "t": title, "a": display, "k": slug(display), "y": 0, "c": 0, "s": shelf,
                   "n": 1 if tier == "now" else 0, "r": "f" if tier == "fan" else "", "p": 9.0 + (3 if tier == "now" else 0)}
            add(rec, override=True)
            continue
        best = max(cands, key=lambda d: (bool(d.get("cover_i")), d.get("edition_count") or 0))
        rec = record(best, display, shelf, tier, True)
        rec["t"] = title
        add(rec, override=True)

    # 3. publisher catalogs
    hand = len(lib)
    known = {}
    for display, name, hint, shelf, tier, cap in rows("book_authors.tsv"):
        for n in (name, display):
            known.setdefault(name_key(n), (display, shelf))
    for title, name, display, shelf, tier in rows("book_picks.tsv"):
        if " and " not in display:
            for n in (name, display):
                known.setdefault(name_key(n), (display, None))
    for alias, target in ALIASES.items():
        if name_key(target) in known:
            known.setdefault(alias, known[name_key(target)])
    fans, tiers = set(), {}
    for title, name, display, shelf, tier in rows("book_picks.tsv"):
        tiers.setdefault(name_key(name), set()).add(tier)
    fans = {k for k, v in tiers.items() if v == {"fan"}} - {name_key(r[1]) for r in rows("book_authors.tsv")}
    novels = {norm_title(r["t"]) for r in lib if r["s"] == "FI" or r["r"]}
    pool, shown, dump = [], {}, []
    report["publishers"] = {}
    for row in rows("book_publishers.tsv"):
        pub, fallback, cap, bar, reject = row[0], row[1], row[2], row[3], "|".join(row[4:])
        docs, good, want = catalog(pub), [], re.sub(r"[^a-z0-9 ]+", "", plain(pub).replace("&", "and"))
        for d in docs:
            # the search is loose: "Scepter" also finds "Sceptre". The publisher must really be on the record.
            on = [x for x in (re.sub(r"[^a-z0-9 ]+", "", re.sub(r"^(brand: |the )", "", plain(x)).replace("&", "and")) for x in d.get("publisher") or [])
                  if x.startswith(want) and not (reject and re.search(reject, x))]
            if not on:
                continue
            t, names = d.get("title") or "", d.get("author_name") or []
            y, cover = d.get("first_publish_year") or 0, d.get("cover_i")
            readers, eds = d.get("readinglog_count") or 0, d.get("edition_count") or 0
            if not t or not names or len(t) > 100 or len(names) > 4 or NOT_A_PERSON.search(names[0]):
                continue
            if JUNK.search(t) or CATALOG_JUNK.search(t) or OFF_TOPIC.search(t):
                continue
            d["_who"] = straight(names[0])
            key = name_key(d["_who"])
            if skip_name([d["_who"]]):
                continue
            if key in AMBIGUOUS and not re.search(AMBIGUOUS[key], plain(names[0])):
                continue
            if key not in known and " ".join(reversed(key.split())) in known and len(key.split()) == 2:
                key, d["_who"] = " ".join(reversed(key.split())), " ".join(reversed(d["_who"].split()))
            if " " not in key and key not in MONONYMS and key not in known and key not in CANON:
                continue   # a bare family name or a publisher's name in the author field
            if key not in known and key not in CANON and (len(d["_who"].split()) > 5 or not re.match(r"[A-ZÀ-Þ]", clean_name(d["_who"]))):
                continue   # several people run together, or not a name
            if not key or not reads_english(d, bool(POPES.match(key))):
                continue
            if skip_name(names) or skip_title(t):
                continue
            # something must show the record is a real book a reader can find: a cover, a recent date, or readers
            if bar == "strict":
                ok = cover and (readers >= 3 or y >= 2005)
            else:
                ok = (cover and (readers >= 1 or eds >= 2 or y >= 1990)) or y >= 2015 or (y >= 2000 and readers >= 2)
            if not ok:
                continue
            # a famous novel in a publisher's own edition is filed under its editor: those stay with the hand list
            nt = norm_title(t)
            if not nt or (nt in novels and len(nt.split()) >= 2):
                continue
            # a book with dozens of publishers is a classic in the public domain: only from an author already on the hand lists
            if len(d.get("publisher") or []) > 12 and (key not in known or not set(re.findall(r"[a-z]+", plain(t))) & COMMON):
                continue
            if key in fans:
                continue
            # a wide catalog also holds books that are not Christian books at all: a book by someone off the hand lists must look like one
            if key not in known:
                about = " ; ".join(d.get("subject") or []) + " ; " + t
                if OTHER_FAITHS.search(about) and not re.search(r"cathol|christian|jesus|church|\\bbibl", about, re.I):
                    continue
                if (d.get("subject") or bar == "strict") and not CHRISTIAN.search(about):
                    continue
            d["_tier"] = "now" if y >= 2015 else "classic"
            d["_s"] = score(d, d["_tier"], False)
            good.append(d)
        good.sort(key=lambda d: -d["_s"])
        pool += [(d, fallback, pub) for d in good[:int(cap)]]
        report["publishers"][pub] = [len(docs), len(good), min(len(good), int(cap))]
        print(f"{pub}: {len(docs)} records, {len(good)} pass, {min(len(good), int(cap))} taken", flush=True)
    pool.sort(key=lambda x: -x[0]["_s"])
    # one way to show each person: the form with a title if there is one, else the form used most
    forms = {}
    for d, fallback, pub in pool:
        forms.setdefault(name_key(d["_who"]), {}).setdefault(clean_name(d["_who"]), 0)
        forms[name_key(d["_who"])][clean_name(d["_who"])] += 1
    per_author = {}
    for d, fallback, pub in pool:
        key = name_key(d["_who"])
        display, own = known.get(key, (None, None))
        vetted = bool(display)
        if not vetted:
            display = CANON.get(key) or max(forms[key], key=lambda f: (bool(re.match(r"(Cardinal|Archbishop|Bishop|St\.|Pope|Blessed|Venerable) ", f)), forms[key][f], len(f)))
            key = name_key(display)
        if per_author.get(key, 0) >= (30 if vetted else 12):
            continue
        rec = record(d, display, shelf_for(d, own or fallback), d["_tier"], False)
        rec["t"] = re.sub(r"\s*\([^)]*\)['\"]?\s*$", "", rec["t"]).strip(" .:;=\"") or rec["t"]
        if rec["t"] == rec["t"].upper():
            rec["t"] = nice_title(rec["t"].lower())
        if re.search(r"[\]=]", rec["t"].replace("[", "", 1).replace("]", "", 1)):
            continue   # a title broken in the record
        rec["p"] = round(rec["p"] - 2.5, 1) if vetted else min(round(rec["p"] - 2.5, 1), 13.5)
        if add(rec):
            per_author[key] = per_author.get(key, 0) + 1
            dump.append(f'{rec["p"]}\t{rec["s"]}\t{rec["y"]}\t{1 if rec["c"] else 0}\t{rec["t"]}\t{rec["a"]}\t{pub}\t{"; ".join((d.get("subject") or [])[:4])}'.replace("\n", " "))
    Path("/tmp/books_pub.tsv").write_text("\n".join(dump))
    print(f"catalogs added {len(lib) - hand} books to {hand} from the hand lists", flush=True)

    lib.sort(key=lambda r: -r["p"])
    (D / "library.json").write_text(json.dumps(lib, ensure_ascii=False, separators=(",", ":")))
    report["total"] = len(lib)
    report["with_cover"] = sum(1 for r in lib if r["c"])
    Path("/tmp/books_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    Path("/tmp/books_weak.txt").write_text("\n".join(weak))
    print(f"DONE {len(lib)} books, {report['with_cover']} with covers, {len(report['missed_authors'])} authors missed, {len(report['missed_picks'])} picks missed", flush=True)


if __name__ == "__main__":
    sys.exit(main())
