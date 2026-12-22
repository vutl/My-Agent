/**
 * Never-share wording for the `answered` context: work authorization and visas, self-identification
 * (gender, ethnicity, disability, veteran status), pay, age and other personal attributes. A row that
 * mentions any of these anywhere (stem, section, hint, placeholder, options or the answer) is never sent
 * to Aya as context. Mirrors the backend's excluded categories (answer_context.py) in a compact form.
 */
const SENSITIVE = new RegExp([
  String.raw`\b(?:right to work|work(?:ing)? (?:authori[sz]\w*|permit|visa|eligibility)|authori[sz]\w* to work|legally\b.*\bwork|eligible to work|employment eligibility)\b`,
  String.raw`\b(?:sponsor\w*|visas?|citizen\w*|nationality|immigration)\b`,
  String.raw`\b(?:gender|sex|sexual orientation|lgbtq?\w*|pronouns?|ethnic\w*|race|racial|disab\w*|veterans?|military status)\b`,
  String.raw`\b(?:salary|salaries|wages?|compensation|pay|pay rate|hourly rate|daily rate|(?:expected|desired|minimum|your) rate)\b`,
  String.raw`\b(?:date of birth|birth ?date|age|how old|religio\w*|marital|married|pregnan\w*|criminal|convictions?)\b`,
  // Vietnamese (accents folded) and Korean equivalents.
  String.raw`\b(?:gioi tinh|chung toc|dan toc|khuyet tat|cuu chien binh|giay phep lao dong|bao lanh visa|quoc tich|luong|muc thu lao|ngay sinh|tuoi|ton giao|hon nhan)\b`,
  "성별|인종|민족|장애|보훈|취업 비자|취업 허가|비자 지원|국적|급여|연봉|시급|생년월일|나이|종교|결혼",
].join("|"));

const fold = (text: string) => text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[đĐ]/g, "d")
  .normalize("NFC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

/** Whether any of the texts touches a sensitive or never-share topic. */
export function sensitiveText(...texts: (string | undefined)[]): boolean {
  return texts.some((text) => !!text && SENSITIVE.test(fold(text)));
}
