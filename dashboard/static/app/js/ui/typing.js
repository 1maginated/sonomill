// typing.js - forms that keep a draft and draw themselves again after each change (24 Dec 2026). A box says "change" when it loses
// focus, and pressing Save is what takes the focus away: drawing the form then takes Save away from under the click, so the first
// click did nothing. A typed box therefore never draws the form. It only wakes Save and Undo while somebody types, and shows the
// value as it will be saved when they leave it. Used by Settings > Connections, Covers, Lyrics and Worker.
export const isTyped = t => t.tagName === 'TEXTAREA' || (t.tagName === 'INPUT' && t.type !== 'checkbox' && t.type !== 'radio');

// form: the element that holds the drawn form. t: the box. html: the form as it would be drawn now. left: the person left the box
export function settle(form, t, html, left) {
  const now = document.createElement('div');
  now.innerHTML = html;
  form.querySelectorAll('.cs-actions button').forEach(b => { const x = now.querySelector('#' + b.id); if (x) b.disabled = x.disabled; });
  if (!left) return;
  const x = now.querySelector('#' + t.id);
  if (x && x.value !== t.value) t.value = x.value;
  const said = now.querySelectorAll('summary');                 // "2 changed from the laptop profile"
  form.querySelectorAll('summary').forEach((el, i) => { if (said[i] && said[i].innerHTML !== el.innerHTML) el.innerHTML = said[i].innerHTML; });
}
