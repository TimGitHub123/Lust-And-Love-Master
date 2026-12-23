export function applyThemeMeta(isLight) {
  const meta = document.getElementById("themeColorMeta");
  if (meta) {
    meta.setAttribute("content", isLight ? "#f4f6fb" : "#090b12");
  }
}
