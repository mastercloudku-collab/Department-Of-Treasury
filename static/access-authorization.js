const accessLevel = document.getElementById('access-level');
const menuPicker = document.getElementById('access-menu-picker');
const menusValue = document.getElementById('access-menus-value');
const rolePicker = document.getElementById('access-role');
const customRoleField = document.getElementById('access-role-custom-field');
const customRoleInput = document.getElementById('access-role-custom');
const passwordInput = document.getElementById('access-password');
const passwordToggle = document.getElementById('access-password-toggle');

if (passwordInput && passwordToggle) {
  passwordToggle.addEventListener('click', () => {
    const reveal = passwordInput.type === 'password';
    passwordInput.type = reveal ? 'text' : 'password';
    passwordToggle.setAttribute('aria-pressed', String(reveal));
    passwordToggle.setAttribute('aria-label', reveal ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi');
    passwordToggle.title = reveal ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi';
  });
}

document.querySelectorAll('.access-table-password').forEach(button => {
  const value = button.querySelector('[data-password-value]');
  const masked = '••••••••';
  button.addEventListener('click', async () => {
    if (button.dataset.visible === 'true') {
      value.textContent = masked;
      button.dataset.visible = 'false';
      delete button.dataset.revealedPassword;
      button.setAttribute('aria-pressed', 'false');
      button.setAttribute('aria-label', 'Tampilkan kata sandi');
      return;
    }
    button.disabled = true;
    try {
      const form = new FormData();
      form.set('csrf', document.querySelector('input[name="csrf"]')?.value || '');
      const response = await fetch(button.dataset.url, {
        method: 'POST', credentials: 'same-origin', body: form,
        headers: { Accept: 'application/json' },
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Kata sandi tidak dapat ditampilkan.');
      button.dataset.revealedPassword = result.password;
      value.textContent = result.password;
      button.dataset.visible = 'true';
      button.setAttribute('aria-pressed', 'true');
      button.setAttribute('aria-label', 'Sembunyikan kata sandi');
    } catch (error) {
      window.alert(error.message || 'Kata sandi tidak dapat ditampilkan.');
    } finally {
      button.disabled = false;
    }
  });
});

if (rolePicker && customRoleField && customRoleInput) {
  const updateRole = () => {
    const custom = rolePicker.value === '__lainnya__';
    customRoleField.hidden = !custom;
    customRoleInput.required = custom;
  };
  rolePicker.addEventListener('change', updateRole);
  updateRole();
}

if (accessLevel && menuPicker && menusValue) {
  const checkboxes = [...menuPicker.querySelectorAll('input[type="checkbox"]')];
  const update = () => {
    const limited = accessLevel.value === 'TERTENTU (Centang Menu)';
    menuPicker.hidden = !limited;
    menusValue.value = JSON.stringify(limited ? checkboxes.filter(box => box.checked).map(box => box.value) : []);
  };
  accessLevel.addEventListener('change', update);
  checkboxes.forEach(box => box.addEventListener('change', update));
  menuPicker.querySelectorAll('[data-access-menu-all]').forEach(button => {
    button.addEventListener('click', () => {
      const checked = button.dataset.accessMenuAll === 'true';
      checkboxes.forEach(box => { box.checked = checked; });
      update();
    });
  });
  update();
}
