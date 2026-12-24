const api = document.body.dataset.api;
async function send(path, method, data, next) {
  const request = () => fetch(api + path, { method, headers: {'Content-Type':'application/json'}, body: JSON.stringify(data) });
  let response = await request();
  if (response.status === 401 && !path.startsWith('/auth/')) {
    if ((await fetch(api + '/auth/refresh',{method:'POST'})).ok) response = await request();
    else return location.assign('/login');
  }
  if (!response.ok) throw Error((await response.json()).detail);
  location.assign(next);
}
function report(error) {
  const box = document.querySelector('#error');
  box.textContent = error.message;
  box.hidden = false;
  box.scrollIntoView();
}
document.querySelector('form[data-url]')?.addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.target;
  const data = {};
  try {
    for (const field of form.elements) {
      if (!field.name) continue;
      if (!field.value && (field.name === 'password' || !form.dataset.method || form.dataset.method === 'POST')) continue;
      data[field.name] = !field.value ? null : field.dataset.kind === 'json' ? JSON.parse(field.value) : field.value;
    }
    await send(form.dataset.url,form.dataset.method || 'POST',data,form.dataset.next);
  } catch (error) {report(error);}
});
document.querySelectorAll('[data-delete]').forEach(button => button.addEventListener('click', event => {
  const data = event.currentTarget.dataset;
  if (confirm('Удалить запись без возможности отмены?')) send(data.delete,'DELETE',undefined,data.next).catch(report);
}));
document.querySelector('#logout')?.addEventListener('click',() => send('/auth/logout','POST',{},'/login').catch(report));
