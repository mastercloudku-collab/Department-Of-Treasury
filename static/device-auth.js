const panel = document.querySelector('[data-device-auth]');
const statusOutput = panel.querySelector('[data-device-status]');
const registration = panel.querySelector('[data-device-register]');
const verification = panel.querySelector('[data-device-verify]');
const recoveryForm = panel.querySelector('[data-device-recover]');
const supportMessage = panel.querySelector('[data-device-support]');

async function submit(payload) {
  const response = await fetch(location.pathname, {
    method: 'POST',
    headers: {'Content-Type': 'application/json', 'X-CSRF-Token': panel.dataset.csrf},
    body: JSON.stringify(payload)
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok || response.redirected) {
    throw new Error(result.error || 'Permintaan tidak dapat diproses. Muat ulang halaman lalu coba lagi.');
  }
  return result;
}

function decodeBase64url(value) {
  return Uint8Array.from(atob(value.replace(/-/g, '+').replace(/_/g, '/')),
    character => character.charCodeAt(0));
}

function encodeBase64url(buffer) {
  const characters = Array.from(new Uint8Array(buffer), value => String.fromCharCode(value));
  return btoa(characters.join('')).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function requestOptions(options, create) {
  const parser = create ? PublicKeyCredential.parseCreationOptionsFromJSON :
    PublicKeyCredential.parseRequestOptionsFromJSON;
  if (parser) return parser.call(PublicKeyCredential, options);
  options.challenge = decodeBase64url(options.challenge);
  if (create) options.user.id = decodeBase64url(options.user.id);
  for (const descriptor of options.allowCredentials || options.excludeCredentials || []) {
    descriptor.id = decodeBase64url(descriptor.id);
  }
  return options;
}

function serialize(credential, create) {
  if (credential.toJSON) return credential.toJSON();
  const {response} = credential;
  const fields = create ? ['clientDataJSON', 'attestationObject'] :
    ['clientDataJSON', 'authenticatorData', 'signature', 'userHandle'];
  const encoded = {};
  for (const field of fields) {
    if (response[field] !== null) encoded[field] = encodeBase64url(response[field]);
  }
  return {id: credential.id, rawId: encodeBase64url(credential.rawId),
    type: credential.type, response: encoded};
}

async function withButton(button, operation) {
  button.disabled = true;
  statusOutput.textContent = '';
  try {
    await operation();
  } catch (error) {
    statusOutput.textContent = error.name === 'NotAllowedError' ?
      'Verifikasi dibatalkan atau perangkat belum disiapkan. Coba lagi.' : error.message;
  } finally {
    button.disabled = false;
  }
}

if (registration || verification) {
  Promise.resolve(window.PublicKeyCredential?.isUserVerifyingPlatformAuthenticatorAvailable?.())
    .catch(() => false)
    .then(available => {
      (registration || verification).hidden = !available;
      supportMessage.hidden = Boolean(available);
    });
}

registration?.addEventListener('submit', event => {
  event.preventDefault();
  const password = registration.elements.password;
  withButton(event.submitter, async () => {
    const {options} = await submit({action: 'begin', password: password.value});
    password.value = '';
    const credential = await navigator.credentials.create({publicKey: requestOptions(options, true)});
    const result = await submit({action: 'finish', credential: serialize(credential, true)});
    panel.querySelector('[data-recovery-code]').textContent = result.recovery;
    panel.querySelector('[data-recovery-result]').hidden = false;
    registration.hidden = true;
  });
});

verification?.addEventListener('click', () => {
  withButton(verification, async () => {
    const options = JSON.parse(panel.dataset.options);
    const credential = await navigator.credentials.get({publicKey: requestOptions(options, false)});
    const result = await submit({action: 'verify', credential: serialize(credential, false)});
    location.assign(result.redirect);
  });
});

recoveryForm?.addEventListener('submit', event => {
  event.preventDefault();
  withButton(event.submitter, async () => {
    const input = recoveryForm.elements.recovery;
    const recovery = input.value;
    input.value = '';
    const result = await submit({action: 'recover', recovery});
    location.assign(result.redirect);
  });
});
