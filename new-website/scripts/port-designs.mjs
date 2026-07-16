#!/usr/bin/env node
/**
 * port-designs.mjs — CarbonCraft catalog porter (re-runnable)
 * ------------------------------------------------------------
 * Reads the canonical legacy catalog (216 products, Shopify CDN image URLs)
 * and emits the new-site data layer:
 *   - lib/data/designs.json    (216 designs, 09-tech-architecture schema)
 *   - lib/data/redirects.json  (legacy /product/[name] -> /design/[slug] 301 map)
 *   - lib/data/ticker.json     (curated verbatim social-proof quotes)
 *
 * Shopify CDN URLs are kept AS-IS (no downloading). Re-run after any catalog
 * update:  `node scripts/port-designs.mjs`
 *
 * Validation is built in: exactly 216 designs, unique slugs, every design has a
 * category + main image, redirects cover all 216. Exits non-zero on failure.
 */

import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, resolve } from 'node:path';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(__dirname, '..');                 // new-website/
const WORKSPACE = resolve(ROOT, '..');                 // CarbonCraft_NewWebsite/
const SRC = resolve(WORKSPACE, 'legacy/website/lib/new_products.json');
const OUT_DIR = resolve(ROOT, 'lib/data');

// ---------------------------------------------------------------------------
// 1. Slug + display-name helpers
// ---------------------------------------------------------------------------

// Generic noise tokens that carry no meaning in a human-readable slug.
const NOISE_TOKENS = new Set(['card', 'studio', 'collection']);

// Special casing applied token-wise when building display names.
const SPECIAL_CASE = {
  mcduck: 'McDuck', nasa: 'NASA', ufo: 'UFO', usa: 'USA', af: 'AF', op: 'OP',
  xauusd: 'XAUUSD', bmw: 'BMW', rcb: 'RCB', csk: 'CSK', dc: 'DC',
  ok: 'OK', tv: 'TV', im: "I'm", dont: "Don't", yoself: 'Yoself',
  wallstreet: 'Wall Street', mcduck_s: "McDuck's",
};

function tokenize(name) {
  return name.toLowerCase().split(/[_\s]+/).filter(Boolean);
}

/** kebab-case slug, noise-stripped, human-readable. Collisions resolved by caller. */
function baseSlug(name) {
  let toks = tokenize(name).filter((t) => !NOISE_TOKENS.has(t));
  // Drop a bare trailing dedup token ("1", "copy") ONLY if something remains.
  while (toks.length > 1 && /^(copy|\d+)$/.test(toks[toks.length - 1])) {
    toks.pop();
  }
  if (toks.length === 0) toks = tokenize(name); // fully-noise name safety net
  return toks.join('-');
}

function titleCaseToken(tok) {
  if (SPECIAL_CASE[tok]) return SPECIAL_CASE[tok];
  if (/^\d+$/.test(tok)) return tok;
  return tok.charAt(0).toUpperCase() + tok.slice(1);
}

function displayName(name) {
  let toks = tokenize(name).filter((t) => !NOISE_TOKENS.has(t));
  // Keep meaningful "copy"/number only when it is the sole disambiguator; drop trailing.
  while (toks.length > 1 && /^(copy|\d+)$/.test(toks[toks.length - 1])) toks.pop();
  if (toks.length === 0) toks = tokenize(name);
  return toks.map(titleCaseToken).join(' ')
    .replace(/\bB Tch\b/gi, 'B*tch')   // preserve legacy self-censor
    .replace(/\bB Tches\b/gi, 'B*tches')
    .replace(/\bO P\b/g, 'OP')         // o_p -> OP (overpowered)
    .replace(/\bMcDuck S\b/g, "McDuck's")
    .trim();
}

// ---------------------------------------------------------------------------
// 2. Category classifier  (exactly one of the 9 buckets)
//    executive | devotional | cricket | anime | crypto | gaming | zodiac
//    | minimal | signature (fallback)
//    Ordered: most-specific / least-ambiguous rule wins first.
// ---------------------------------------------------------------------------

const ZODIAC = ['taurus', 'aquarius', 'cancer', 'capricorn', 'gemini', 'leo',
  'libra', 'pisces', 'scorpio', 'virgo', 'aries', 'sagittarius', 'zodiac'];

const CRYPTO = ['bitcoin', 'crypto', 'xauusd', 'trader', 'ethereum', 'blockchain',
  'hodl', 'satoshi', 'day_trader'];

// Anime / manga / Pokemon / Sanrio / cartoon-character fandom.
const ANIME = ['naruto', 'goku', 'lucario', 'charizard', 'char', 'blazing',
  'mew', 'lugia', 'squirtle', 'blastoise', 'gengar', 'pika', 'pikachu',
  'hello_kitty', 'kitty', 'pompompurin', 'patrick', 'samurai',
  'blue_eyes_white_dragon', 'hunter_license', 'dragon_of_the_east',
  'script_dragon', 'vincent_van_goku'];

// Games: card games, board games, video-game IP, playing-card art.
const GAMING = ['uno', 'monopoly', 'ace_of_spades', 'king_of_spades',
  'queen_of_hearts', 'joker', 'kingdom_tears', 'umbrella_corporation',
  'ace_of_monopoly'];

const DEVOTIONAL = ['mahakaal', 'mahakal', 'mahadev', 'shiva', 'shiv', 'bhole',
  'om', 'ganesh', 'ganesha', 'krishna', 'hanuman', 'ram', 'durga', 'kali',
  'devotional', 'trishul', 'trishula'];

const CRICKET = ['rcb', 'csk', 'ipl', 'virat', 'kohli', 'dhoni', 'cricket',
  'rohit', 'gambhir', 'mumbai_indians', 'chennai'];

// Wealth / luxury / status / finance / hustle / luxury-brand / car.
const EXECUTIVE = ['millionaire', 'millionaires', 'billionaire', 'billionaires',
  'forbes', 'wolf', 'wallstreet', 'wall', 'stratton', 'oakmont', 'mcduck',
  'scrooge', 'hustle', 'hustler', 'hustlers', 'grind', 'rich', 'money',
  'franklin', 'benjamin', 'onyx', 'premier', 'exclusive', 'sovereign',
  'obsidian', 'sugar_daddy', 'sugar', 'daddy', 'greed', 'unlimited',
  'worldwide', 'broke', 'debit', 'suits', 'rolex', 'goyard', 'patagonia',
  'audi', 'maserati', 'porshe', 'porsche', 'lambo', 'lamborghini', 'apple',
  'american_greed', 'american', 'treat', 'yoself', 'never_satisfied',
  'a_cent', 'cent', 'o_p', 'veni', 'vidi', 'vici', 'stay_humble', 'freedom',
  'international', 'poor', 'invest', 'take_risks', 'risk_everything',
  'momento_mori', 'ace_of_skull'];

// Abstract / line-art / nature / geometric / typographic / city / signature-neutral.
const MINIMAL = ['geometric', 'topographical', 'topographic', 'mountain', 'line',
  'organic', 'retro', 'mandala', 'nature', 'flower', 'flowers', 'daisy',
  'shrubbery', 'wave', 'hokusai', 'mosaic', 'melting', 'diamond', 'train_tracks',
  'paper_plane', 'lighthouse', 'depths', 'galactic', 'astro', 'ufo', 'aerial',
  'geometric_wave', 'head_of_flowers', 'mother_nature', 'retrocam', 'retro_wave',
  'retro_cassette', 'cassette', 'smiley', 'sprinkle', 'moon', 'dagger', 'sword',
  'nasa', 'ancient_egypt', 'egypt', 'all_seeing_eye', 'pyramid', 'boise',
  'los_angeles', 'houston', 'miami', 'san_antonio', 'phoenix', 'san_diego',
  'new_york', 'skyline', 'city', 'grumpy', 'peek_a_boo', 'hangin', 'pirate_ship',
  'howl', 'weight_of_the_world', 'topographical_map'];

function hasAny(name, list) {
  const n = name.toLowerCase();
  return list.some((kw) => {
    // Multi-token keywords (with underscore) match as an exact sub-phrase.
    if (kw.includes('_')) return new RegExp(`(^|_)${kw}($|_)`).test(n);
    // Single tokens match on a whole-token boundary only — never a loose
    // substring (otherwise 'om' hits "freedom"/"kingdom", etc.).
    return new RegExp(`(^|_)${kw}($|_)`).test(n);
  });
}

function classify(name) {
  const n = name.toLowerCase();
  // 1. zodiac — exact sign token (unambiguous)
  if (ZODIAC.some((s) => new RegExp(`(^|_)${s}($|_)`).test(n))) return 'zodiac';
  // 2. devotional (empty in current catalog, but keep the rule for future updates)
  if (hasAny(n, DEVOTIONAL)) return 'devotional';
  // 3. cricket (empty in current catalog)
  if (hasAny(n, CRICKET)) return 'cricket';
  // 4. crypto / trader
  if (hasAny(n, CRYPTO)) return 'crypto';
  // 5. anime / fandom characters
  if (hasAny(n, ANIME)) return 'anime';
  // 6. gaming
  if (hasAny(n, GAMING)) return 'gaming';
  // 7. executive (wealth/luxury/status)
  if (hasAny(n, EXECUTIVE)) return 'executive';
  // 8. minimal (abstract/nature/typographic/city)
  if (hasAny(n, MINIMAL)) return 'minimal';
  // 9. fallback
  return 'signature';
}

// ---------------------------------------------------------------------------
// 3. Finish extraction from variant image filenames
//    Ordered most-specific -> generic; first hit per variant wins.
// ---------------------------------------------------------------------------

const FINISH_PATTERNS = [
  ['matte black', ['matteblack']],
  ['mirror black', ['mirrorblack']],
  ['mirror blue', ['mirrorblue']],
  ['mirror gold', ['mirrorgold']],
  ['mirror silver', ['mirrorsilver']],
  ['carbon fiber', ['carbonfiber']],
  ['sapphire blue', ['sapphireblue']],
  ['brushed gold', ['brushedgold']],
  ['brushed blue', ['brushedblue']],
  ['rose gold', ['rosegold']],
  ['neo lime', ['neolime']],
  ['rainbow chrome', ['rainbowchrome']],
  ['gunmetal', ['gunmetal']],
  ['brushed', ['brushed']],
  ['sapphire', ['sapphire']],
  ['rainbow', ['rainbow']],
  ['mirror', ['mirror']],
  ['brass', ['brass', 'bras']],
  ['silver', ['silver']],
  ['gold', ['golden', 'gold']],
  ['matte', ['matte']],
  ['neo', ['neo']],
  ['chrome', ['chrome']],
  ['copper', ['copper']],
  ['white', ['white']],
  ['black', ['black']],
  ['red', ['red']],
  ['blue', ['blue']],
  ['green', ['green']],
  ['purple', ['purple']],
  ['pink', ['pink']],
  ['orange', ['orange']],
  ['yellow', ['yellow']],
  ['steel', ['steel']],
];

function finishFromFilename(url) {
  let fn = url.split('/').pop().split('?')[0].toLowerCase();
  fn = fn.replace(/\.(png|jpe?g|webp)$/, '');
  fn = fn.replace(/[_-]?[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/, ''); // uuid
  fn = fn.replace(/[_-]/g, ''); // de-separate for substring matching
  for (const [label, keys] of FINISH_PATTERNS) {
    if (keys.some((k) => fn.includes(k))) return label;
  }
  return null;
}

function extractFinishes(variants) {
  const seen = [];
  for (const url of variants || []) {
    const f = finishFromFilename(url);
    if (f && !seen.includes(f)) seen.push(f);
  }
  return seen;
}

// ---------------------------------------------------------------------------
// 4. Tags
// ---------------------------------------------------------------------------
function buildTags(name, category) {
  const toks = tokenize(name).filter((t) => !NOISE_TOKENS.has(t) && !/^(copy|\d+)$/.test(t));
  const tags = new Set([category, ...toks]);
  if (['charizard', 'char', 'blazing', 'mew', 'lugia', 'squirtle', 'blastoise',
    'gengar', 'lucario', 'pika'].some((k) => name.includes(k))) {
    tags.add('pokemon');
  }
  if (name.includes('goku')) tags.add('dragon-ball');
  if (name.includes('uno') || name.includes('monopoly') || name.includes('spades')
    || name.includes('hearts')) tags.add('games');
  return [...tags].filter(Boolean);
}

// ---------------------------------------------------------------------------
// 5. Build designs + redirects
// ---------------------------------------------------------------------------
const DEFAULT_NAME_SLOT = { x: 8, y: 78, maxWidth: 60, align: 'left', color: 'steel' };

function build() {
  const raw = JSON.parse(readFileSync(SRC, 'utf8'));
  const products = raw.products;
  if (!Array.isArray(products)) throw new Error('Source missing products[]');

  const usedSlugs = new Map(); // slug -> legacy_name (for collision reporting)
  const designs = [];
  const redirects = {};

  for (const p of products) {
    const legacy_name = p.name;
    // Art-truth overrides: legacy product names that do NOT match their artwork
    // (verified visually against the renders). The customer buys what they see,
    // so slug/display follow the ART; legacy_name keeps the 301 mapping intact.
    const ART_OVERRIDES = {
      aquarius_copy: { slug: 'aries', display: 'Aries' }, // art is Aries, not Aquarius
      pisces_copy: { slug: 'sagittarius', display: 'Sagittarius' }, // art is Sagittarius
    };
    const override = ART_OVERRIDES[legacy_name];

    let slug = override?.slug ?? baseSlug(legacy_name);
    if (usedSlugs.has(slug)) {
      // deterministic collision resolution: append -2, -3, ...
      let i = 2;
      while (usedSlugs.has(`${slug}-${i}`)) i++;
      slug = `${slug}-${i}`;
    }
    usedSlugs.set(slug, legacy_name);

    const category = classify(legacy_name);
    const finishes = extractFinishes(p.images?.variants);

    designs.push({
      slug,
      legacy_name,
      display_name: override?.display ?? displayName(legacy_name),
      category,
      tags: buildTags(legacy_name, category),
      finishes,
      bestseller: false,
      story_line: '',
      name_slot: { ...DEFAULT_NAME_SLOT },
      render_status: 'flat-crop',
      production_type: p.category, // legacy 'laser' | 'color'
      images: {
        main: p.images?.main || '',
        variants: p.images?.variants || [],
      },
    });

    redirects[`/product/${legacy_name}`] = `/design/${slug}`;
  }

  return { designs, redirects };
}

// ---------------------------------------------------------------------------
// 6. Ticker — curated verbatim social-proof (see plan/evidence/mining-output.json)
//    Chosen for variety: owner-experience, delight, price-defense, legality-defense,
//    long-term-usage. Hinglish kept verbatim; like-counts parsed from '(+N)';
//    handles split out. source_url null (self-verifying links added later).
// ---------------------------------------------------------------------------
function buildTicker() {
  return [
    // --- owner experience / verified purchase ---
    { quote: 'Bhai ye mene kravaya hai — Mere total 3349 lge hai paise', handle: null, platform: 'youtube', likes: 2, source_url: null },
    { quote: "I'm very happy with the customized card.", handle: '@SumitDeshmukh5', platform: 'youtube', likes: 1, source_url: null },
    { quote: 'Hye bro thankyou so much for making a short video on my card ❤ I really surprise', handle: '@mrmeshao9083', platform: 'youtube', likes: 6, source_url: null },
    { quote: 'I have a American express change into titanium and Uno rivers design ❤❤❤🎉', handle: '@Mayakori-g9n', platform: 'youtube', likes: 6, source_url: null },
    { quote: 'broo i have itt', handle: '@supreet_65385', platform: 'instagram', likes: null, source_url: null },
    { quote: 'Safe he Mera dost ne bhi banaya tha. Me bhi bana ke soch raha hu', handle: null, platform: 'youtube', likes: null, source_url: null },
    // --- long-term usage / "it works" ---
    { quote: 'Bro I have been using it for 3 years, and I have not faced any issue in Cash Withdrawal, Online Transactions, Tap n Pay, all modes are working absolutely fine.', handle: '@TheLostHuman18', platform: 'youtube', likes: null, source_url: null },
    { quote: 'Yes bro work karta hai', handle: '@hiteshkhairnar5037', platform: 'youtube', likes: 1, source_url: null },
    { quote: 'Mere pass already onecard metal hai, public notice toh karti hai metal card rare jo hai❤', handle: null, platform: 'youtube', likes: 1, source_url: null },
    // --- legality defense ---
    { quote: '100 % legal hai ... No one is using your details it is a clear modified card', handle: '@tuntudun', platform: 'youtube', likes: null, source_url: null },
    // --- price defense ---
    { quote: 'Rs 2999, thank me later', handle: '@dhruvmodi7414', platform: 'youtube', likes: null, source_url: null },
    { quote: 'Definitely affordable.. stop overreacting', handle: '@godknows2729', platform: 'youtube', likes: 5, source_url: null },
    { quote: "If you think it's too much then it's not for you.", handle: '@EL12111', platform: 'youtube', likes: null, source_url: null },
    { quote: '3000 rupees it\'s very good price for indian consumers and in abroad it costs a lot of money like 100$ to 200$', handle: '@meow6104', platform: 'youtube', likes: null, source_url: null },
    // --- delight / desire ---
    { quote: 'Coolest card I have ever watched', handle: '@ITZzzcyberOG', platform: 'youtube', likes: null, source_url: null },
    { quote: 'Bhai bahut accha lag rha h❤ aise hi karte rho', handle: '@Ruchisingh__01', platform: 'youtube', likes: 8, source_url: null },
    { quote: 'Bohut Sundar dikh rha hai, literally wow❤', handle: '@E_Z_R__V4', platform: 'youtube', likes: null, source_url: null },
    { quote: 'This is what I called a modern art', handle: '@Blue-God', platform: 'youtube', likes: null, source_url: null },
    { quote: 'This does look sexy, NGL', handle: null, platform: 'youtube', likes: 1, source_url: null },
    { quote: 'its amazing that such service is available in India too, that\'s really great.', handle: '@piyushkhanduri8572', platform: 'youtube', likes: null, source_url: null },
    // --- India-wide / reach ---
    { quote: 'Ji Bhai all over india delivery available hai', handle: '@hiteshkhairnar5037', platform: 'youtube', likes: null, source_url: null },
    { quote: 'Mein Nepal se hu .. I really like this type of card', handle: null, platform: 'youtube', likes: 13, source_url: null },
    // --- tap request (feeds TapNpay upsell) ---
    { quote: 'Please get tap supported, I will get 2. Final card looks awesome', handle: null, platform: 'youtube', likes: null, source_url: null },
    // --- business-idea admiration ---
    { quote: 'Kya khatarnak idea hai bhai ..❤❤', handle: null, platform: 'youtube', likes: 1, source_url: null },
  ];
}

// ---------------------------------------------------------------------------
// 7. Validation
// ---------------------------------------------------------------------------
function validate(designs, redirects) {
  const errors = [];
  if (designs.length !== 216) errors.push(`expected 216 designs, got ${designs.length}`);

  const slugs = new Set();
  for (const d of designs) {
    if (slugs.has(d.slug)) errors.push(`duplicate slug: ${d.slug}`);
    slugs.add(d.slug);
    if (!d.category) errors.push(`missing category: ${d.legacy_name}`);
    if (!d.images.main) errors.push(`missing main image: ${d.legacy_name}`);
  }

  const redirectCount = Object.keys(redirects).length;
  if (redirectCount !== designs.length) {
    errors.push(`redirects (${redirectCount}) do not cover all designs (${designs.length})`);
  }
  for (const d of designs) {
    if (redirects[`/product/${d.legacy_name}`] !== `/design/${d.slug}`) {
      errors.push(`redirect missing/mismatched for ${d.legacy_name}`);
    }
  }
  return errors;
}

// ---------------------------------------------------------------------------
// 8. Reporting
// ---------------------------------------------------------------------------
function report(designs) {
  const dist = {};
  for (const d of designs) dist[d.category] = (dist[d.category] || 0) + 1;
  console.log('\n=== Category distribution ===');
  Object.entries(dist).sort((a, b) => b[1] - a[1]).forEach(([c, n]) => console.log(`  ${c.padEnd(11)} ${n}`));

  console.log('\n=== 10 sample slug mappings (legacy_name -> slug -> display_name) ===');
  const step = Math.floor(designs.length / 10);
  for (let i = 0; i < 10; i++) {
    const d = designs[i * step];
    console.log(`  ${d.legacy_name}  ->  ${d.slug}  ->  "${d.display_name}"  [${d.category}]`);
  }

  const withFinishes = designs.filter((d) => d.finishes.length).length;
  console.log(`\n=== Finishes: ${withFinishes}/${designs.length} designs have parsed finish variants ===`);
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------
function main() {
  const { designs, redirects } = build();
  const ticker = buildTicker();

  const errors = validate(designs, redirects);
  if (errors.length) {
    console.error('\n✗ VALIDATION FAILED:');
    errors.forEach((e) => console.error('  - ' + e));
    process.exit(1);
  }

  mkdirSync(OUT_DIR, { recursive: true });
  writeFileSync(resolve(OUT_DIR, 'designs.json'), JSON.stringify(designs, null, 2) + '\n');
  writeFileSync(resolve(OUT_DIR, 'redirects.json'), JSON.stringify(redirects, null, 2) + '\n');
  writeFileSync(resolve(OUT_DIR, 'ticker.json'), JSON.stringify(ticker, null, 2) + '\n');

  console.log('✓ Wrote lib/data/designs.json   (' + designs.length + ' designs)');
  console.log('✓ Wrote lib/data/redirects.json (' + Object.keys(redirects).length + ' redirects)');
  console.log('✓ Wrote lib/data/ticker.json    (' + ticker.length + ' quotes)');
  report(designs);
  console.log('\n✓ Validation passed.');
}

main();
