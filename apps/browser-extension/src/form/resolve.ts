/**
 * Resolver L0: deterministic mapping from a form field to a profile key (keys.json).
 *
 * Signals, strongest first: the autocomplete token, the label (English, Vietnamese, Korean), the
 * input type, then the name/id attribute. Context vetoes a match: a "Name" under References or
 * Education is not the applicant's name. A field that reads as a question ("Will you require
 * sponsorship?") is left to the user (screening answers come in S3). No model call, ever.
 */

import type { Field } from "./types";

export interface Resolution {
  key: string | null;
  rule: string;
}

export function norm(text: string): string {
  return text
    .toLowerCase()
    .replace(/đ/g, "d")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .normalize("NFC")
    .replace(/[_\-[\].]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

/** name/id attributes split into words: job_application[firstName] -> "job application first name". */
export function attrWords(text: string): string {
  return norm(text.replace(/([a-z])([A-Z])/g, "$1 $2"));
}

const AUTOCOMPLETE: Record<string, string> = {
  name: "full_name", "given-name": "first_name", "additional-name": "middle_name", "family-name": "last_name", email: "email",
  tel: "phone", "tel-national": "phone", "address-level2": "city", country: "country",
  "country-name": "country", organization: "current_company", "organization-title": "current_title",
  url: "website", "street-address": "address", "address-line1": "address",
};

// Someone other than the applicant: references, emergency contacts, managers, referrers.
const OTHER_PERSON = /\b(references?|referees?|referrers?|referred by|referrals?|emergency|next of kin|managers?|supervisors?|recruiters?|spouse|parents?|guardians?|hiring)\b|nguoi tham chieu|nguoi gioi thieu|khan cap|추천|비상|보호자/;
const EDUCATION = /\b(education|academic|school history)\b|hoc van|학력/;
const EMPLOYMENT = /\b(employment|work experience|work history|experience|previous (job|employer)s?)\b|kinh nghiem|경력/;
const PHONE_GROUP = /^(phone|phone number|mobile|telephone|so dien thoai|dien thoai|전화번호|휴대폰)$/;
const LOCATION_QUESTION = /^where (are you|do you) (currently )?(located|based|live)\??$|^ban dang (o|song) (o )?dau\??$/;
const QUESTION = /\?|？/;

// Label rules over the normalised label (diacritics removed). Order matters: the first match wins.
const LABEL_RULES: [string | null, RegExp][] = [
  [null, /\b(preferred|nick ?name|maiden)\b|ten goi khac/],
  [null, /\b(password|captcha|verification code|otp)\b|mat khau|비밀번호/],
  ["middle_name", /^(legal )?middle ?names?\b|^ten dem$|^ten lot$/],
  ["given_name", /^(legal )?(given|fore) ?names?\b/],
  ["first_name", /^(legal )?first ?name\b|^first$|^ten$/],
  ["last_name", /^(legal )?(last|family) ?name\b|^surname\b|^last$|^ho$|^성$/],
  ["full_name_vi", /^ho (va )?ten\b/],
  ["full_name", /^(your |legal |full |applicant'?s? |candidate )?(full )?(legal )?name( \(.*\))?$|^성명$|^이름$/],
  ["email", /\be ?mail\b|이메일|thu dien tu/],
  ["phone", /\b(phone|mobile|telephone|cell)\b|so dien thoai|dien thoai|^sdt$|전화|휴대|연락처/],
  ["linkedin", /linked ?in/],
  ["github", /git ?hub/],
  [null, /\bcompany\b|cong ty|회사/],                  // "Company website" is not the applicant's website
  ["website", /\b(website|portfolio|personal (site|url|page)|homepage|blog)\b|trang ca nhan|포트폴리오|홈페이지/],
  ["city", /^(current )?city\b|city of residence|location \(city\)|^thanh pho\b|^도시$/],
  [null, /\bcode\b/],                                  // "Country code"
  ["country", /^(current )?country\b|country of residence|^quoc gia\b|^국가$/],
  ["location", /^(current )?location\b|where are you (currently )?(located|based)|^noi o hien tai|^dia diem\b|^거주지/],
  ["address", /^(home |street |mailing |current |permanent )?address\b|^dia chi\b|^주소/],
  ["nationality", /^(nationality|citizenship)$|^quoc tich$|^국적$/],
];

const CURRENT_JOB: [string, RegExp][] = [
  ["current_company", /(current|present|most recent) (company|employer)|cong ty hien tai|현재 (회사|직장)/],
  ["current_title", /(current|present|most recent) (job )?(title|position|role)|chuc (vu|danh) hien tai|현재 직(책|위)/],
];
const EDUCATION_RULES: [string, RegExp][] = [
  ["school", /^(school|university|college|institution)( name)?$|^truong\b|^학교|^대학/],
  ["degree", /^degree\b|^bang cap|^학위/],
];
const FILE_RULES: [string, RegExp][] = [
  ["cover_letter", /cover letter|thu xin viec|자기소개서/],
  ["resume", /resume|\bcv\b|curriculum vitae|so yeu ly lich|ho so|이력서/],
];
const ATTR_RULES: [string, RegExp][] = [
  ["middle_name", /\bmiddle ?name\b/],
  ["first_name", /\b(first ?name|given ?name|fname)\b/],
  ["last_name", /\b(last ?name|family ?name|surname|lname)\b/],
  ["email", /\be ?mail\b/],
  ["phone", /\b(phone|mobile|tel)\b/],
  ["linkedin", /linked ?in/],
  ["github", /git ?hub/],
];

function first(rules: [string | null, RegExp][], text: string): [string | null, RegExp] | undefined {
  return text ? rules.find(([, pattern]) => pattern.test(text)) : undefined;
}

export function resolveField(field: Field): Resolution {
  const label = norm(field.label);
  const section = norm(field.section);
  const attrs = attrWords(`${field.name} ${field.id}`);
  if (field.kind === "file") {
    // The label first, then the block's title, then name/id, then container classes ("uploadResume").
    const hit = first(FILE_RULES, label) || first(FILE_RULES, section) || first(FILE_RULES, attrs)
      || first(FILE_RULES, attrWords(field.context || ""));
    return hit ? { key: hit[0], rule: `file:${hit[0]}` } : { key: null, rule: "file:unknown" };
  }
  if (OTHER_PERSON.test(section) || OTHER_PERSON.test(label)) return { key: null, rule: "context:other-person" };
  if (LOCATION_QUESTION.test(label)) return { key: "location", rule: "label:location-question" };
  if (QUESTION.test(field.label) || field.label.length > 80) return { key: null, rule: "question" };
  if (field.kind === "checkbox" || field.kind === "checkbox-group") return { key: null, rule: "choice" };
  for (const [key, pattern] of CURRENT_JOB) if (pattern.test(label)) return { key, rule: `label:${key}` };
  if (EDUCATION.test(section)) {
    const hit = first(EDUCATION_RULES, label);
    return hit ? { key: hit[0], rule: `education:${hit[0]}` } : { key: null, rule: "context:education" };
  }
  if (EMPLOYMENT.test(section)) return { key: null, rule: "context:employment" };
  // A "Country" picker grouped with the phone number is the dialling code, not the country of residence.
  if (PHONE_GROUP.test(section) && !/phone|mobile|dien thoai|전화|휴대/.test(label) && field.kind !== "tel") {
    return { key: null, rule: "context:phone-group" };
  }

  const tokens = field.autocomplete.toLowerCase().split(/\s+/).filter((t) => t && !/^(on|off|section-.*|shipping|billing|home|work|mobile)$/.test(t));
  const token = tokens[tokens.length - 1];
  if (token && AUTOCOMPLETE[token]) return { key: AUTOCOMPLETE[token], rule: `autocomplete:${token}` };

  const byLabel = first(LABEL_RULES, label);
  if (byLabel) return byLabel[0] ? { key: byLabel[0], rule: `label:${byLabel[0]}` } : { key: null, rule: "label:excluded" };
  if (!label && field.placeholder) {
    const byPlaceholder = first(LABEL_RULES, norm(field.placeholder));
    if (byPlaceholder?.[0]) return { key: byPlaceholder[0], rule: `placeholder:${byPlaceholder[0]}` };
  }
  if (field.kind === "email") return { key: "email", rule: "type:email" };
  if (field.kind === "tel") return { key: "phone", rule: "type:tel" };
  const byAttr = first(ATTR_RULES, attrs);
  if (byAttr?.[0]) return { key: byAttr[0], rule: `attr:${byAttr[0]}` };
  return { key: null, rule: "unknown" };
}

/** Form-level pass: a lone "이름"/"Tên" next to a family-name field means the given name. */
export function resolveForm(fields: Field[]): void {
  for (const field of fields) {
    const resolution = resolveField(field);
    field.key = resolution.key;
    field.rule = resolution.rule;
  }
  if (fields.some((field) => field.key === "last_name")) {
    for (const field of fields) {
      if (field.key === "full_name" && /^(이름|ten|name)$/.test(norm(field.label))) {
        field.key = field.label.trim() === "이름" ? "given_name" : "first_name";
        field.rule = "form:given-name-beside-family-name";
      }
    }
  }
}
