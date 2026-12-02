/**
 * Pictograms a model can place in a ```svg block with
 *   <use href="#icon-drone" x="10" y="20" width="48" height="48"/>
 * Each is a 48×48 <symbol>; strokes and fills use a neutral ink and soft tints so
 * they read in any diagram. Keep the list in sync with VISUALS_GUIDE (backend).
 */
const INK = "#3d4f66";
const SOFT = "#dbe6f5";
const WARM = "#f6e3c8";
const GREEN = "#d6ecdd";

const stroke = `fill="none" stroke="${INK}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"`;

export const ICONS: Record<string, string> = {
  drone: `
    <ellipse cx="11" cy="13" rx="8" ry="2.6" ${stroke}/><ellipse cx="37" cy="13" rx="8" ry="2.6" ${stroke}/>
    <ellipse cx="11" cy="35" rx="8" ry="2.6" ${stroke}/><ellipse cx="37" cy="35" rx="8" ry="2.6" ${stroke}/>
    <path d="M14 15 L19 20 M34 15 L29 20 M14 33 L19 28 M34 33 L29 28" ${stroke}/>
    <rect x="17" y="18" width="14" height="12" rx="4" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <circle cx="24" cy="24" r="2" fill="${INK}"/>`,
  person: `
    <circle cx="24" cy="12" r="6" fill="${WARM}" stroke="${INK}" stroke-width="2"/>
    <path d="M12 42 C12 30 17 22 24 22 C31 22 36 30 36 42 Z" fill="${SOFT}" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>`,
  people: `
    <circle cx="17" cy="14" r="5" fill="${WARM}" stroke="${INK}" stroke-width="2"/>
    <circle cx="32" cy="16" r="4.5" fill="${WARM}" stroke="${INK}" stroke-width="2"/>
    <path d="M6 40 C6 29 11 23 17 23 C23 23 28 29 28 40 Z" fill="${SOFT}" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>
    <path d="M26 40 C26 31 29 25 32 25 C37 25 42 30 42 40 Z" fill="${GREEN}" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>`,
  building: `
    <rect x="11" y="6" width="26" height="38" rx="2" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M17 13h4M27 13h4M17 20h4M27 20h4M17 27h4M27 27h4" ${stroke}/>
    <rect x="21" y="34" width="6" height="10" fill="#ffffff" stroke="${INK}" stroke-width="2"/>`,
  house: `
    <path d="M6 23 L24 8 L42 23" ${stroke}/>
    <rect x="11" y="21" width="26" height="21" fill="${WARM}" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>
    <rect x="20" y="29" width="8" height="13" fill="#ffffff" stroke="${INK}" stroke-width="2"/>
    <rect x="14" y="25" width="5" height="5" fill="#ffffff" stroke="${INK}" stroke-width="1.6"/>`,
  door: `
    <rect x="13" y="5" width="22" height="38" rx="2" fill="${WARM}" stroke="${INK}" stroke-width="2"/>
    <circle cx="30" cy="25" r="1.8" fill="${INK}"/><path d="M8 43h32" ${stroke}/>`,
  car: `
    <path d="M7 30 L10 21 C11 18 13 17 16 17 H32 C35 17 37 18 38 21 L41 30 Z" fill="${SOFT}" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>
    <rect x="5" y="29" width="38" height="8" rx="3" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M14 21 H34 L36 28 H12 Z" fill="#ffffff" stroke="${INK}" stroke-width="1.6" stroke-linejoin="round"/>
    <circle cx="14" cy="38" r="4" fill="#ffffff" stroke="${INK}" stroke-width="2"/><circle cx="34" cy="38" r="4" fill="#ffffff" stroke="${INK}" stroke-width="2"/>`,
  tower: `
    <path d="M24 16 L16 44 M24 16 L32 44 M19 33 H29 M18 39 H30" ${stroke}/>
    <circle cx="24" cy="13" r="3" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M15 7 C11 11 11 16 15 20 M33 7 C37 11 37 16 33 20 M10 3 C4 9 4 18 10 24 M38 3 C44 9 44 18 38 24" ${stroke}/>`,
  satellite: `
    <rect x="18" y="18" width="12" height="12" rx="2" fill="${SOFT}" stroke="${INK}" stroke-width="2" transform="rotate(45 24 24)"/>
    <rect x="3" y="20" width="12" height="8" fill="${GREEN}" stroke="${INK}" stroke-width="2"/>
    <rect x="33" y="20" width="12" height="8" fill="${GREEN}" stroke="${INK}" stroke-width="2"/>
    <path d="M15 24h3M30 24h3M24 33v6M20 42h8" ${stroke}/>`,
  cloud: `
    <path d="M14 36 C7 36 5 29 10 26 C9 18 18 15 22 20 C25 12 37 13 37 22 C44 22 45 36 36 36 Z" fill="${SOFT}" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>`,
  server: `
    <rect x="9" y="6" width="30" height="11" rx="2" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <rect x="9" y="19" width="30" height="11" rx="2" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <rect x="9" y="32" width="30" height="11" rx="2" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <circle cx="15" cy="11.5" r="1.6" fill="${INK}"/><circle cx="15" cy="24.5" r="1.6" fill="${INK}"/><circle cx="15" cy="37.5" r="1.6" fill="${INK}"/>`,
  phone: `
    <rect x="15" y="4" width="18" height="40" rx="4" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <rect x="18" y="9" width="12" height="26" fill="#ffffff" stroke="${INK}" stroke-width="1.4"/><circle cx="24" cy="39" r="1.6" fill="${INK}"/>`,
  laptop: `
    <rect x="10" y="10" width="28" height="20" rx="2" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M5 36 H43 L40 31 H8 Z" fill="#ffffff" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>`,
  camera: `
    <rect x="6" y="15" width="36" height="24" rx="4" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M16 15 L19 10 H29 L32 15" ${stroke}/><circle cx="24" cy="27" r="7" fill="#ffffff" stroke="${INK}" stroke-width="2"/>`,
  database: `
    <ellipse cx="24" cy="11" rx="14" ry="5" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M10 11 V37 C10 40 16 42 24 42 C32 42 38 40 38 37 V11" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <path d="M10 20 C10 23 16 25 24 25 C32 25 38 23 38 20 M10 29 C10 32 16 34 24 34 C32 34 38 32 38 29" ${stroke}/>`,
  chip: `
    <rect x="13" y="13" width="22" height="22" rx="3" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <rect x="19" y="19" width="10" height="10" fill="#ffffff" stroke="${INK}" stroke-width="1.6"/>
    <path d="M19 6v7M24 6v7M29 6v7M19 35v7M24 35v7M29 35v7M6 19h7M6 24h7M6 29h7M35 19h7M35 24h7M35 29h7" ${stroke}/>`,
  robot: `
    <rect x="11" y="14" width="26" height="22" rx="5" fill="${SOFT}" stroke="${INK}" stroke-width="2"/>
    <circle cx="19" cy="24" r="3" fill="#ffffff" stroke="${INK}" stroke-width="2"/><circle cx="29" cy="24" r="3" fill="#ffffff" stroke="${INK}" stroke-width="2"/>
    <path d="M24 14 V8 M20 31 H28 M11 25 H7 M37 25 H41" ${stroke}/><circle cx="24" cy="7" r="2" fill="${INK}"/>`,
  tree: `
    <circle cx="24" cy="17" r="11" fill="${GREEN}" stroke="${INK}" stroke-width="2"/>
    <path d="M24 28 V44 M24 34 L19 30 M24 32 L29 28" ${stroke}/>`,
  doc: `
    <path d="M12 5 H29 L37 13 V43 H12 Z" fill="#ffffff" stroke="${INK}" stroke-width="2" stroke-linejoin="round"/>
    <path d="M29 5 V13 H37 M17 21h15M17 27h15M17 33h10" ${stroke}/>`,
};

export const ICON_NAMES = Object.keys(ICONS);

/** <defs> with every icon as a 48×48 symbol, inserted into model-drawn SVG before sanitising. */
export function iconDefs(): string {
  return (
    "<defs>" +
    Object.entries(ICONS)
      .map(([name, body]) => `<symbol id="icon-${name}" viewBox="0 0 48 48">${body}</symbol>`)
      .join("") +
    "</defs>"
  );
}
