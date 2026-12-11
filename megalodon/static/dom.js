export const byId = id => document.getElementById(id);
export const el = (tag, text) => Object.assign(document.createElement(tag), {textContent: text ?? ""});
export const select = values => {
  const field = el("select");
  values.forEach(v => field.add(new Option(v, v)));
  return field;
};
export const labeled = (name, field) => {
  const label = el("label", name);
  label.append(field);
  return label;
};
