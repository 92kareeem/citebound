"""Function words, left out of the overlap between a claim and its evidence.

Without them, "Our office in Bogotá is closed on Mondays" overlaps a refund
policy in Spanish on "en" and "los" alone, and passes.

Each list keeps only the most frequent articles, prepositions, conjunctions,
pronouns and auxiliaries. A word that is also an English content word is left
out ("die", "son", "con", "hat", "door", "van", "plus", "non", "mit", "com").
The other languages' words are only left out of a claim that has more of them
than English function words, so English answers, including foreign names and
phrases quoted in them, are cut exactly as before; see
``grounding._claim_terms``. Chinese, Japanese and Thai are matched on character
pairs, where a function-word list does not apply.

Words are compared after NFKC, as ``words`` produces them.
"""

from __future__ import annotations

ENGLISH = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can",
        "do", "does", "for", "from", "had", "has", "have", "if", "in", "into",
        "is", "it", "its", "may", "must", "not", "of", "on", "or", "should",
        "that", "the", "their", "there", "these", "this", "to", "was", "were",
        "will", "with", "you", "your", "we", "our", "they", "them", "he", "she",
        "his", "her",
    }
)  # fmt: skip

_OTHER_LANGUAGES = {
    "spanish": frozenset(
        {
            "el", "la", "los", "las", "un", "una", "unos", "unas", "de", "del",
            "al", "en", "que", "por", "para", "es", "está", "están", "ser", "se",
            "su", "sus", "lo", "le", "les", "como", "más", "pero", "este", "esta",
            "estos", "estas", "ese", "esa", "muy", "puede", "pueden", "nos",
            "nuestro", "nuestra", "entre", "desde", "hasta",
        }
    ),
    "portuguese": frozenset(
        {
            "os", "um", "uma", "uns", "umas", "da", "dos", "das", "em", "na",
            "nas", "ao", "aos", "às", "pelo", "pela", "pelos", "pelas",
            "são", "estão", "seu", "sua", "seus", "suas", "mais", "mas", "isso",
            "isto", "pode", "podem",
        }
    ),
    "french": frozenset(
        {
            "le", "les", "une", "des", "du", "au", "aux", "et", "ou", "qui",
            "dans", "sur", "avec", "sans", "est", "sont", "être", "été", "ce",
            "cette", "ces", "sa", "ses", "leur", "leurs", "il", "ils", "elle",
            "elles", "nous", "vous", "ne", "pas", "mais", "peut", "peuvent",
        }
    ),
    "german": frozenset(
        {
            "der", "das", "dem", "des", "ein", "eine", "einen", "einem", "einer",
            "eines", "und", "oder", "aber", "ist", "sind", "wird", "werden",
            "wurde", "haben", "von", "zu", "im", "auf", "für", "bei", "nach",
            "als", "auch", "nicht", "sich", "es", "sie", "er", "wir", "ihr",
            "ihre", "ihren", "kann", "können", "muss", "müssen", "dass", "wie",
            "noch", "nur",
        }
    ),
    "italian": frozenset(
        {
            "il", "lo", "gli", "uno", "di", "della", "dei", "delle", "da", "su",
            "tra", "fra", "che", "sono", "essere", "si", "più", "anche",
            "questo", "questa", "può", "possono", "alla", "ai", "alle", "nel",
            "nella",
        }
    ),
    "dutch": frozenset(
        {
            "het", "een", "op", "te", "dat", "voor", "met", "zijn", "niet",
            "aan", "om", "ook", "bij", "naar", "wordt", "worden", "kunnen", "moet",
            "moeten", "deze", "dit", "maar", "uit", "nog", "geen",
        }
    ),
    "russian": frozenset(
        {
            "во", "не", "на", "со", "что", "как", "но", "по", "из", "за", "от",
            "до", "для", "об", "это", "этот", "эта", "эти", "он", "она", "они",
            "мы", "вы", "его", "её", "их", "был", "была", "были", "быть", "есть",
            "может", "могут", "или", "же", "бы", "ли", "при", "без", "так",
        }
    ),
    "hindi": frozenset(
        {
            "के", "का", "की", "को", "में", "से", "पर", "और", "है", "हैं", "था",
            "थे", "थी", "यह", "वह", "ये", "वे", "एक", "भी", "तो", "ही", "लिए",
            "कर", "किया", "गया", "जो", "कि", "या", "हो", "होता", "होती", "होते",
            "सकते", "सकता", "सकती", "नहीं", "अपने", "अपना", "इस", "उस", "तक",
            "द्वारा", "साथ",
        }
    ),
    "arabic": frozenset(
        {
            "في", "من", "على", "إلى", "عن", "مع", "هذا", "هذه", "التي", "الذي",
            "أن", "إن", "كان", "لا", "ما", "أو", "ثم", "قد", "كل", "بين",
        }
    ),
}  # fmt: skip

OTHER_LANGUAGES = frozenset().union(*_OTHER_LANGUAGES.values())
STOPWORDS = ENGLISH | OTHER_LANGUAGES
