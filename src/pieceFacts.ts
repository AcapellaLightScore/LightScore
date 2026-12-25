// What a score says about itself that its booklet and its line in the index show: who it is by, and
// for which voices.

/** What notation programs write where nobody named a composer. */
const NOBODY = /^(composer|komponist(in)?|compositor|compositeur|music21|unknown|unbekannt|anonymous composer|composer ?\/ ?arranger|your name)$/i;

/**
 * The composer as a cover prints it: one line, without the years ("Mozart (1756-1791)") and without
 * the words before the name ("Musik: ...", "Music by ...").
 */
export function composerName(raw: string | null | undefined): string {
  const name = (raw ?? '')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)[0]
    ?.replace(/\s+/g, ' ')
    .replace(/^(musik( und text)?|music( and lyrics)?|melodie|melody|komponist(in)?|composer|composed|komponiert)\s*(:|\bby\b|\bvon\b)\s*/i, '')
    .replace(/\s*[([]?\s*(\*|†|c\.|ca\.|um|b\.|geb\.)?\s*\d{4}\s*([-–—/]\s*(\d{2,4})?)?\s*[)\]]?\s*$/i, '')
    .replace(/[,;]\s*$/, '')
    .trim();
  return !name || NOBODY.test(name) ? '' : name;
}

/** Sorted as in a catalogue: by the last name; "J. S. Bach" and "Johann Sebastian Bach" stand together. */
export function composerOrder(name: string): string {
  const words = name.replace(/,.*$/, '').split(' ');
  return name.includes(',') ? name : [words[words.length - 1], ...words.slice(0, -1)].join(' ');
}

const VOICES: [RegExp, string][] = [
  [/^(sopran[oi]?s?|sopr?\.?|soprani|s)$/i, 'S'],
  [/^(mezzo-?sopran[oi]?|mezzo\.?|mez\.?|ms)$/i, 'M'],
  [/^(alt[oi]?s?|contralto|a)$/i, 'A'],
  [/^(tenor[ei]?s?|ten\.?|t)$/i, 'T'],
  [/^(bariton[eoi]?s?|bar\.?)$/i, 'B'],
  [/^(bass[oi]?|basse|basses|bässe|b)$/i, 'B'],
];

/** The voices a part's name stands for ("Sopran 1" S, "Sopran / Alt" SA), or null for anything else. */
function lettersOf(name: string): string | null {
  const letters = name.split(/\s*(?:\/|\+|&|,|\bund\b|\band\b)\s*/i).map((word) => {
    const bare = word.replace(/^\(?(\d+|[ivx]+)[.)]?\s+/i, '').replace(/\s*(\d+|[ivx]+|solo)\.?$/i, '').trim();
    return VOICES.find(([is]) => is.test(bare))?.[1];
  });
  return letters.every(Boolean) ? letters.join('') : null;
}

/** "SATB", as on a printed choral edition -- or '' where a part is no choir voice by name. */
export function voicing(names: string[]): string {
  const letters = names.map((name) => lettersOf(name.trim()));
  return letters.length > 0 && letters.length <= 12 && letters.every(Boolean) ? letters.join('') : '';
}
