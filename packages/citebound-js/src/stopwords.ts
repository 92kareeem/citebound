/**
 * Function words, left out of the overlap between a claim and its evidence.
 * Port of stopwords.py; see it and `claimTerms` in grounding.ts for the rules.
 * The parity file pins both lists to the Python ones.
 */

export const ENGLISH: ReadonlySet<string> = new Set([
  "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "do", "does", "for",
  "from", "had", "has", "have", "he", "her", "his", "if", "in", "into", "is", "it", "its",
  "may", "must", "not", "of", "on", "or", "our", "she", "should", "that", "the", "their",
  "them", "there", "these", "they", "this", "to", "was", "we", "were", "will", "with", "you",
  "your",
]);

const OTHER_BY_LANGUAGE: Record<string, readonly string[]> = {
  spanish: [
    "al", "como", "de", "del", "desde", "el", "en", "entre", "es", "esa", "ese", "esta",
    "estas", "este", "estos", "está", "están", "hasta", "la", "las", "le", "les", "lo", "los",
    "muy", "más", "nos", "nuestra", "nuestro", "para", "pero", "por", "puede", "pueden", "que",
    "se", "ser", "su", "sus", "un", "una", "unas", "unos",
  ],
  portuguese: [
    "ao", "aos", "da", "das", "dos", "em", "estão", "isso", "isto", "mais", "mas", "na", "nas",
    "os", "pela", "pelas", "pelo", "pelos", "pode", "podem", "seu", "seus", "sua", "suas",
    "são", "um", "uma", "umas", "uns", "às",
  ],
  french: [
    "au", "aux", "avec", "ce", "ces", "cette", "dans", "des", "du", "elle", "elles", "est",
    "et", "il", "ils", "le", "les", "leur", "leurs", "mais", "ne", "nous", "ou", "pas", "peut",
    "peuvent", "qui", "sa", "sans", "ses", "sont", "sur", "une", "vous", "été", "être",
  ],
  german: [
    "aber", "als", "auch", "auf", "bei", "das", "dass", "dem", "der", "des", "ein", "eine",
    "einem", "einen", "einer", "eines", "er", "es", "für", "haben", "ihr", "ihre", "ihren",
    "im", "ist", "kann", "können", "muss", "müssen", "nach", "nicht", "noch", "nur", "oder",
    "sich", "sie", "sind", "und", "von", "werden", "wie", "wir", "wird", "wurde", "zu",
  ],
  italian: [
    "ai", "alla", "alle", "anche", "che", "da", "dei", "della", "delle", "di", "essere", "fra",
    "gli", "il", "lo", "nel", "nella", "più", "possono", "può", "questa", "questo", "si",
    "sono", "su", "tra", "uno",
  ],
  dutch: [
    "aan", "bij", "dat", "deze", "dit", "een", "geen", "het", "kunnen", "maar", "met", "moet",
    "moeten", "naar", "niet", "nog", "om", "ook", "op", "te", "uit", "voor", "worden", "wordt",
    "zijn",
  ],
  russian: [
    "без", "бы", "был", "была", "были", "быть", "во", "вы", "для", "до", "его", "есть", "её",
    "же", "за", "из", "или", "их", "как", "ли", "могут", "может", "мы", "на", "не", "но", "об",
    "он", "она", "они", "от", "по", "при", "со", "так", "что", "эта", "эти", "это", "этот",
  ],
  hindi: [
    "अपना", "अपने", "इस", "उस", "एक", "और", "कर", "का", "कि", "किया", "की", "के", "को", "गया",
    "जो", "तक", "तो", "था", "थी", "थे", "द्वारा", "नहीं", "पर", "भी", "में", "यह", "या", "ये",
    "लिए", "वह", "वे", "सकता", "सकती", "सकते", "साथ", "से", "ही", "है", "हैं", "हो", "होता",
    "होती", "होते",
  ],
  arabic: [
    "أن", "أو", "إلى", "إن", "التي", "الذي", "بين", "ثم", "على", "عن", "في", "قد", "كان", "كل",
    "لا", "ما", "مع", "من", "هذا", "هذه",
  ],
};

export const OTHER_LANGUAGES: ReadonlySet<string> = new Set(Object.values(OTHER_BY_LANGUAGE).flat());

export const STOPWORDS: ReadonlySet<string> = new Set([...ENGLISH, ...OTHER_LANGUAGES]);
