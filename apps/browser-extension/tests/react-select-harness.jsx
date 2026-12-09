// Real upstream widgets, bundled only for tests. Keep captured labels and question structure intact.
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import Select from "react-select";

function Picker({ index, prefix, portal, multi, cssOnly }) {
  const [value, setValue] = useState(multi ? [] : null);
  const labels = index === 0 ? ["Free", "Plus", "Pro"] : ["yes", "no"];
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
