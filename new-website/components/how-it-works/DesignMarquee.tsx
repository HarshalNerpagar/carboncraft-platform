// components/how-it-works/DesignMarquee.tsx — Step 1's two-row design marquee (CarbonCoSkins
// idiom). Pure CSS: each row renders its tile list twice and a keyframe translates the track
// (see .marquee-* in globals.css). Top row drifts right, bottom row drifts left, seamless
// infinite loop, ~48-56s per lap. Pauses on hover; prefers-reduced-motion freezes both rows to
// a static strip. Tiles are the 5 local hero renders plus 10 bold CDN designs, framed with a
// steel-light hairline so they read as distinct thumbnails inside the light STEP card. Images
// load lazily (next/image default, not priority).
import { FadeImage } from "@/components/ui/CardImage";
import { cn } from "@/lib/cn";

interface Tile {
  src: string;
  name: string;
}

// Top row: 3 local renders interleaved with 5 bold CDN designs.
const ROW_TOP: Tile[] = [
  { src: "/hero/ace-of-spades.webp", name: "Ace of Spades" },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/brasspreview_98008f19-0393-46ca-be64-9ca7a49210e3.png?v=1728435831",
    name: "Monopoly Man",
  },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/Blackpreview_23c0c5f4-2fcf-4be4-8d63-644c452940a9.png?v=1727727114",
    name: "King of Spades",
  },
  { src: "/hero/millionaires-club-gold.webp", name: "Millionaires Club Gold" },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/SCARFACE_PREVIEW_573bfe64-44e0-4789-84b0-bfc0e3539df4.png?v=1749844727",
    name: "Scarface",
  },
  { src: "/hero/crossed-keys.webp", name: "Crossed Keys" },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/Blackpreview_fb1a3ad6-5536-4881-bae8-58c7eac68c93.png?v=1727726908",
    name: "Joker",
  },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/goldpreview_10729c8c-fe17-4dcb-8e1b-982eef033756.png?v=1709053560",
    name: "Rolex",
  },
];

// Bottom row: 2 local renders interleaved with 5 more bold CDN designs.
const ROW_BOTTOM: Tile[] = [
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/CarbonPreview.png?v=1725576532",
    name: "Carbon Black",
  },
  { src: "/hero/monopoly.webp", name: "Monopoly" },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/Redpreview_8329dfe6-c7f8-444a-8eca-77c8adca2ee1.png?v=1727724648",
    name: "Dragon",
  },
  { src: "/hero/millionaires-club.webp", name: "Millionaires Club" },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/products/brasspreview_1.png?v=1681792112",
    name: "Batman",
  },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/monopolymanphonebrasspreview.png?v=1769548078",
    name: "Money Talks",
  },
  {
    src: "https://cdn.shopify.com/s/files/1/0569/6680/7742/files/GoldPreview_5369a948-0556-4eb5-9317-7a1736cd9007.png?v=1693857303",
    name: "Billionaires Club",
  },
];

// Per-tile margin-right IS the gap: it keeps translateX(-50%) landing exactly one copy over,
// so the loop stays seamless (a flex `gap` would break the -50% math on an odd tile count).
function Tiles({ tiles, muted }: { tiles: Tile[]; muted?: boolean }) {
  return (
    <div className="flex shrink-0" aria-hidden={muted}>
      {tiles.map((t, i) => (
        <div
          key={`${t.name}-${i}`}
          className="relative mr-3 aspect-[900/573] w-[144px] shrink-0 overflow-hidden rounded-xl border border-steel-light bg-surface sm:mr-4 sm:w-[184px]"
        >
          <FadeImage
            src={t.src}
            alt={muted ? "" : `${t.name} metal card design`}
            fill
            sizes="184px"
            className="object-contain"
          />
        </div>
      ))}
    </div>
  );
}

// Soft edge fade so tiles dissolve into the box edges instead of hard-cropping.
const EDGE_FADE = {
  WebkitMaskImage: "linear-gradient(to right, transparent, #000 5%, #000 95%, transparent)",
  maskImage: "linear-gradient(to right, transparent, #000 5%, #000 95%, transparent)",
} as const;

function Row({ tiles, dir }: { tiles: Tile[]; dir: "left" | "right" }) {
  return (
    <div className="marquee-viewport overflow-hidden" style={EDGE_FADE}>
      <div
        className={cn(
          "marquee-track",
          dir === "right" ? "marquee-track--right" : "marquee-track--left",
        )}
      >
        <Tiles tiles={tiles} />
        <Tiles tiles={tiles} muted />
      </div>
    </div>
  );
}

export function DesignMarquee() {
  return (
    <div className="-mx-6 mt-5 space-y-3 sm:-mx-8 sm:space-y-4">
      <Row tiles={ROW_TOP} dir="right" />
      <Row tiles={ROW_BOTTOM} dir="left" />
    </div>
  );
}
