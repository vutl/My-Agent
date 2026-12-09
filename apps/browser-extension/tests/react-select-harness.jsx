// Real upstream widgets, bundled only for tests. Keep captured labels and question structure intact.
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import Select from "react-select";

function Picker({ index, prefix, portal, multi, cssOnly }) {
  const [value, setValue] = useState(multi ? [] : null);
  // Exact options of the captured micro1 Q4, Q5 and Q8 (from the page's own question data).
  const labels = [
    ["I don’t have one", "Free", "Plus", "Go", "Pro"],
    ["Yes", "No, but I can create one before Monday", "No"],
    ["Yes, I have access already", "No, but I'm willing to get access before starting", "No"],
  ][index] ?? ["Yes", "No"];
  return <Select options={labels.map((label) => ({ label, value: label }))} value={value} onChange={setValue}
    classNamePrefix={cssOnly ? undefined : prefix} isMulti={multi} isClearable hideSelectedOptions={false}
    menuPortalTarget={portal ? document.body : undefined} placeholder="Select an option..." />;
}

window.mountReactSelect = ({ prefix = "react-select", portal = false, multi = false, cssOnly = false } = {}) => {
  const controls = [...document.querySelectorAll("input[role='combobox']")];
  controls.forEach((input, index) => {
    const control = input.closest("[class*='__control']");
    const container = control.parentElement;
    container.replaceChildren();
    const root = createRoot(container);
    flushSync(() => root.render(<Picker {...{ index, prefix, portal, multi, cssOnly }} />));
  });
};
