"use strict";
const h = React.createElement;
async function request(path, value) {
  const options = value ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(value)} : {};
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.error || "Request failed");
  return data;
}
function Form({fields, label, submit}) {
  const [busy, setBusy] = React.useState(false);
  async function save(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(fields.map(([key, , kind]) => {
      const value = form.elements.namedItem(key).value;
      return [key, kind === "number" ? Number(value) : value];
    }));
    setBusy(true);
    try { if (await submit(data)) form.reset(); } finally { setBusy(false); }
  }
  return h("form", {onSubmit: save}, ...fields.map(([key, label, kind, options]) => h("label", {key}, label,
    kind === "select" ? h("select", {name: key, required: true}, options.map(value => h("option", {key: value, value}, value))) :
      h("input", {name: key, required: true, type: kind, maxLength: kind === "text" ? 180 : undefined,
        min: kind === "number" ? 1 : undefined, max: kind === "number" ? 100000 : undefined}))),
    h("button", {disabled: busy}, label));
}
function Record({row, spec, save, onError}) {
  const [history, setHistory] = React.useState(null);
  return h("article", null, h("h3", null, "Record " + row.id), h("pre", null, JSON.stringify(row, null, 2)),
    h("details", null, h("summary", null, spec.action),
      h(Form, {fields: spec.change, label: spec.action, submit: async data => {
        const ok = await save("/api/records/" + row.id + "/action", data);
        if (ok) setHistory(null);
        return ok;
      }})),
    h("button", {type: "button", onClick: async () => {
      if (history) { setHistory(null); return; }
      try { setHistory(await request("/api/records/" + row.id + "/history")); } catch (error) { onError(error.message); }
    }}, history ? "Hide revisions" : "Show revisions"),
    history && h("pre", null, JSON.stringify(history, null, 2)));
}
function App() {
  const [spec, setSpec] = React.useState(null);
  const [rows, setRows] = React.useState([]);
  const [status, setStatus] = React.useState("");
  React.useEffect(() => {
    Promise.all([request("/api/schema"), request("/api/records")]).then(([schema, records]) => {
      document.title = schema.title;
      setSpec(schema);
      setRows(records);
    }).catch(error => setStatus(error.message));
  }, []);
  async function save(path, value) {
    try {
      await request(path, value);
    } catch (error) { setStatus(error.message); return false; }
    try { setRows(await request("/api/records")); setStatus("Saved."); }
    catch (error) { setStatus("Saved, but refresh failed: " + error.message); }
    return true;
  }
  return h(React.Fragment, null, h("header", null, h("p", {className: "eyebrow"}, "LOCAL DEVSECOPS WORKSHOP"),
    h("h1", null, spec?.title || "Industry lab"), h("p", null, spec?.summary || "")),
    h("main", null, h("section", null, h("h2", null, "Create a record"),
       spec && h(Form, {fields: spec.fields, label: "Create", submit: data => save("/api/records", data)})),
       h("section", null, h("h2", null, "Records"), h("p", {role: "status", id: "status"}, status),
         !rows.length && h("p", null, "No records yet."),
         rows.map(row => h(Record, {key: row.id, row, spec, save, onError: setStatus})))));
}
ReactDOM.createRoot(document.querySelector("#app")).render(h(App));
