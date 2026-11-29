// BM25 keyword retrieval over the methodology and inspection-guideline corpus
// (corpus.json, built by `python -m src.build_assistant_corpus`).
//
// No embedding model is needed, so retrieval costs nothing and works with any LLM. Latin
// text is split into words; Chinese, Japanese and Korean text into overlapping character
// pairs, so a question in either script can match the mixed English/Chinese docs.

export interface CorpusChunk {
  id: string;
  path: string;
  title: string;
  heading: string;
  text: string;
}

export interface Corpus {
  version: number;
  chunks: CorpusChunk[];
}

export interface DocHit {
  chunk: CorpusChunk;
  score: number;
}

const STOPWORDS = new Set(
  (
    "a an and are as at be by for from has have how in is it its of on or that the this to " +
    "was what when where which who why with does do can not no vs per than into about"
  ).split(" "),
);

const CJK = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]/u;
const TOKEN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Hangul}]+|[\p{L}\p{N}]+/gu;

export function tokenize(text: string): string[] {
  const tokens: string[] = [];
  for (const match of String(text ?? "").normalize("NFKC").toLowerCase().matchAll(TOKEN)) {
    const piece = match[0];
    if (CJK.test(piece[0])) {
      const chars = [...piece];
      if (chars.length === 1) tokens.push(piece);
      for (let index = 0; index < chars.length - 1; index += 1) {
        tokens.push(chars[index] + chars[index + 1]);
      }
    } else if (!STOPWORDS.has(piece) && (piece.length > 1 || /\d/.test(piece))) {
      tokens.push(piece);
    }
  }
  return tokens;
}

export interface DocIndex {
  search(query: string, limit?: number): DocHit[];
  size: number;
}

export function createDocIndex(corpus: Corpus, k1 = 1.2, b = 0.75): DocIndex {
  const chunks = corpus.chunks ?? [];
  const termFrequencies: Array<Map<string, number>> = [];
  const documentFrequency = new Map<string, number>();
  let totalLength = 0;

  for (const chunk of chunks) {
    // Headings and titles say what a section is about, so they count twice.
    const tokens = tokenize(`${chunk.title} ${chunk.heading} ${chunk.heading} ${chunk.text}`);
    const frequencies = new Map<string, number>();
    for (const token of tokens) frequencies.set(token, (frequencies.get(token) ?? 0) + 1);
    for (const token of frequencies.keys()) {
      documentFrequency.set(token, (documentFrequency.get(token) ?? 0) + 1);
    }
    termFrequencies.push(frequencies);
    totalLength += tokens.length;
  }
  const lengths = termFrequencies.map((frequencies) =>
    [...frequencies.values()].reduce((sum, count) => sum + count, 0)
  );
  const averageLength = chunks.length ? totalLength / chunks.length : 1;

  return {
    size: chunks.length,
    search(query: string, limit = 4): DocHit[] {
      const terms = [...new Set(tokenize(query))];
      if (!terms.length) return [];
      const hits: DocHit[] = [];
      termFrequencies.forEach((frequencies, index) => {
        let score = 0;
        for (const term of terms) {
          const frequency = frequencies.get(term);
          if (!frequency) continue;
          const df = documentFrequency.get(term) ?? 0;
          const idf = Math.log(1 + (chunks.length - df + 0.5) / (df + 0.5));
          score += idf * (frequency * (k1 + 1)) /
            (frequency + k1 * (1 - b + b * lengths[index] / averageLength));
        }
        if (score > 0) hits.push({ chunk: chunks[index], score });
      });
      hits.sort((left, right) => right.score - left.score || left.chunk.id.localeCompare(right.chunk.id));
      return hits.slice(0, Math.max(1, Math.min(limit, 6)));
    },
  };
}

export function excerpt(text: string, maxChars = 900): string {
  const clean = String(text ?? "").replace(/\s+/g, " ").trim();
  return clean.length > maxChars ? `${clean.slice(0, maxChars)}…` : clean;
}
