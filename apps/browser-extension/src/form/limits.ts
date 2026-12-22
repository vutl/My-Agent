/** Answer caps shared with the backend (plan §0): a form limit can lower them, never raise them. */
export const TEXT_MAX = 500;
export const TEXTAREA_MAX = 5000;
export const DRAFT_PREVIEW = 200;
export const answerCap = (input?: string) => input === "textarea" ? TEXTAREA_MAX : TEXT_MAX;
