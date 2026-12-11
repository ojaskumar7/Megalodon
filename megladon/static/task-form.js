import {byId, el, labeled, select} from "./dom.js";

const operators = [
  ["eq", "Text equals"], ["num_eq", "Number equals"], ["gt", "Greater than"],
  ["gte", "At least"], ["lt", "Less than"], ["lte", "At most"]
];

function condition(columns, holder) {
  const field = el("fieldset");
  field.append(el("legend", "Condition"));
  const column = select(columns), operator = el("select"), value = el("input");
  column.name = "column"; operator.name = "op"; value.name = "value";
  operators.forEach(([code, name]) => operator.add(new Option(name, code)));
  field.append(labeled("Column", column), labeled("Operator", operator), labeled("Value", value));
  const remove = el("button", "Remove condition");
  remove.type = "button"; remove.className = "secondary";
  remove.onclick = () => {
    if (holder.children.length > 1) field.remove();
    holder.querySelector("button").disabled = holder.children.length === 1;
  };
  field.append(remove);
  holder.append(field);
  holder.querySelector("button").disabled = holder.children.length === 1;
}

export function renderTask(columns) {
  const root = byId("options"), task = byId("task").value;
  root.replaceChildren();
  if (task === "aggregate") {
    const group = select(columns), value = select(columns);
    group.id = "group"; value.id = "value";
    if (columns.length > 1) value.selectedIndex = 1;
    root.append(labeled("Group column", group), labeled("Sum column", value));
  } else if (task === "filter") {
    const holder = el("div"), add = el("button", "Add condition");
    add.type = "button"; add.className = "secondary";
    add.onclick = () => condition(columns, holder);
    condition(columns, holder);
    root.append(el("p", "Keep rows that match all conditions."), holder, add);
  } else {
    const fields = el("fieldset"); fields.append(el("legend", "Expected numeric columns"));
    columns.forEach(name => {
      const checkbox = el("input");
      checkbox.type = "checkbox"; checkbox.value = name;
      fields.append(labeled(name, checkbox));
    });
    root.append(fields);
  }
}

export function specification() {
  const task = byId("task").value;
  if (task === "aggregate") return {task, group: byId("group").value, value: byId("value").value};
  if (task === "profile") {
    const marked = byId("options").querySelectorAll("input:checked");
    return {task, numeric_columns: Array.from(marked, field => field.value)};
  }
  const conditions = Array.from(byId("options").querySelectorAll("fieldset"), field => ({
    column: field.elements.column.value, op: field.elements.op.value, value: field.elements.value.value
  }));
  return {task, conditions};
}
