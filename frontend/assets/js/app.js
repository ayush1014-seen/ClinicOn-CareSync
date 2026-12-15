const initNavigation = () => {
  const nav = document.querySelector('[data-nav-root]');
  const toggle = nav.querySelector('[data-nav-toggle]');
  const more = nav.querySelector('.nav-dropdown button');
  const expanded = () => more?.getAttribute('aria-expanded') === 'true';
  const close = () => {
    nav.classList.remove('is-open');
    toggle.setAttribute('aria-expanded', 'false');
    more?.setAttribute('aria-expanded', 'false');
  };
  toggle.addEventListener('click', () => {
    if (nav.classList.contains('is-open')) return close();
    nav.classList.add('is-open');
    toggle.setAttribute('aria-expanded', 'true');
  });
  more?.addEventListener('click', () => more.setAttribute('aria-expanded', String(!expanded())));
  const outside = event => {
    if (!nav.contains(event.target)) close();
    else if (more && !more.parentElement.contains(event.target)) more.setAttribute('aria-expanded', 'false');
  };
  document.addEventListener('focusin', outside);
  document.addEventListener('click', event => {
    outside(event);
    if (event.target.closest('a')) close();
  });
  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    if (expanded()) {
      more.setAttribute('aria-expanded', 'false');
      more.focus();
    } else if (nav.classList.contains('is-open')) {
      close();
      toggle.focus();
    }
  });
  matchMedia('(max-width: 1190px)').addEventListener('change', close);
  const links = [...nav.querySelectorAll('[data-nav-link]')].filter(link => link.pathname === location.pathname);
  const mark = () => {
    const current = links.find(link => link.hash === location.hash) || links[0];
    links.forEach(link => {
      link.classList.toggle('is-current', link === current);
      if (link === current) link.setAttribute('aria-current', link.hash ? 'location' : 'page');
      else link.removeAttribute('aria-current');
    });
  };
  mark();
  window.addEventListener('hashchange', mark);
};

const initFields = () => {
  document.querySelectorAll('.field > span:first-child').forEach(caption => {
    const control = caption.parentElement.querySelector('input:not([type=hidden]),select,textarea');
    if (!control?.id || control.labels?.length) return;
    const label = document.createElement('label');
    label.htmlFor = control.id;
    label.textContent = caption.textContent;
    caption.replaceChildren(label);
  });
  document.querySelectorAll('input[type=password]').forEach(input => {
    const wrap = document.createElement('div');
    wrap.className = 'field-password-wrap';
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-label', 'Show password');
    button.setAttribute('aria-pressed', 'false');
    button.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-eye"/></svg>';
    button.addEventListener('click', () => {
      input.type = input.type === 'password' ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(input.type === 'text'));
    });
    input.before(wrap);
    wrap.append(input, button);
  });
};

const initForms = () => {
  const dialog = document.querySelector('.modal-dialog');
  document.querySelectorAll('main form').forEach(form => {
    const action = form.elements.namedItem('action')?.value;
    const cancel = form.elements.namedItem('status')?.value === 'cancelled';
    const prompt = form.dataset.confirm || (action === 'reject_doctor_request'
      ? 'Reject this doctor application?'
      : action === 'cancel_appointment' || cancel ? 'Cancel this appointment request?' : '');
    let confirmed = false;
    form.addEventListener('submit', event => {
      if (form.hasAttribute('aria-busy')) return event.preventDefault();
      const button = event.submitter;
      if (prompt && !confirmed) {
        event.preventDefault();
        dialog.querySelector('h2').textContent = prompt;
        dialog.returnValue = '';
        dialog.addEventListener('close', () => {
          if (dialog.returnValue !== 'confirm') return;
          confirmed = true;
          form.requestSubmit(button || undefined);
          confirmed = false;
        }, {once: true});
        dialog.showModal();
        return;
      }
      form.setAttribute('aria-busy', 'true');
      button?.classList.add('is-loading');
    });
  });
  window.addEventListener('pageshow', () => {
    document.querySelectorAll('main form[aria-busy]').forEach(form => form.removeAttribute('aria-busy'));
    document.querySelectorAll('.is-loading').forEach(button => button.classList.remove('is-loading'));
  });
};

const initAuthTabs = () => {
  const buttons = document.querySelectorAll('[data-auth-tab]');
  const panels = document.querySelectorAll('[data-auth-panel]');
  if (!buttons.length || !panels.length) return;

  const activate = (name) => {
    buttons.forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.authTab === name));
      button.classList.toggle('is-active', button.dataset.authTab === name);
    });
    panels.forEach((panel) => {
      panel.classList.toggle('is-active', panel.dataset.authPanel === name);
    });
  };

  activate(document.querySelector("[data-auth-tab].is-active")?.dataset.authTab || "login");
  buttons.forEach((button) => {
    button.addEventListener('click', () => activate(button.dataset.authTab));
  });
};


// Keep a single, short-lived selection across the server's sign-in redirect.
const recall = key => {
  try { return sessionStorage.getItem(key); } catch { return null; }
};
const remember = (key, value) => {
  try {
    if (value) sessionStorage.setItem(key, value);
    else sessionStorage.removeItem(key);
  } catch { /* Storage may be unavailable in private browsing. */ }
};

const initSlotPicker = () => {
  const zone = document.querySelector('#booking-zone');
  if (!zone) return;
  const doctor = zone.dataset.doctorId;
  const target = zone.querySelector('[data-slot-target]');
  const picker = zone.querySelector('[data-doctor-picker]');
  picker?.addEventListener('change', () => {
    if (!picker.value) return;
    const url = new URL(location.href);
    url.searchParams.set('doctor', picker.value);
    url.searchParams.delete('slot');
    url.hash = 'booking-zone';
    location.assign(url);
  });
  const grid = zone.querySelector('.slot-calendar-grid');
  if (!grid) return;
  const days = [...grid.querySelectorAll('.slot-day-card')];
  if (!days.length) return;
  const entries = [...grid.querySelectorAll('[data-preview-slot],[data-slot-value]:enabled')];
  const valueOf = node => node.dataset.previewSlot || node.dataset.slotValue;
  const key = 'clinic-visit';
  const [id, time, expires] = (recall(key) || '').split('|');
  const requested = new URLSearchParams(location.search).get('slot');
  const saved = id === doctor && Number(expires) > Date.now() ? time : '';
  const choice = target?.value || requested || saved;
  const selected = entries.find(entry => valueOf(entry) === choice);
  const summary = document.createElement('p');
  summary.className = 'selection';
  summary.setAttribute('role', 'status');
  (target ? grid : zone.querySelector('.auth-panel')).prepend(summary);
  const dates = document.createElement('div');
  dates.className = 'dates';
  grid.before(dates);
  const show = day => {
    days.forEach((item, index) => {
      item.hidden = item !== day;
      dates.children[index].setAttribute('aria-pressed', String(item === day));
    });
  };
  days.forEach(day => {
    const button = document.createElement('button');
    button.type = 'button';
    const weekday = document.createElement('small');
    weekday.textContent = day.querySelector('strong').textContent;
    const date = day.querySelector('span').textContent;
    button.append(weekday, document.createTextNode(date));
    button.setAttribute('aria-label', weekday.textContent + ' ' + date + ', ' + day.querySelector('small').textContent);
    button.addEventListener('click', () => {
      if (!day.hidden) return;
      mark(null);
      remember(key, null);
      const url = new URL(location.href);
      if (url.searchParams.has('slot')) {
        url.searchParams.delete('slot');
        history.replaceState(history.state, '', url);
      }
      if (target) {
        target.value = '';
        target.dispatchEvent(new Event('change', { bubbles:true }));
      }
      show(day);
    });
    dates.append(button);
  });
  const mark = active => {
    entries.forEach(entry => {
      entry.classList.toggle('is-selected', entry === active);
      if (target) entry.setAttribute('aria-pressed', String(entry === active));
    });
    summary.textContent = '';
    if (!active) return;
    const day = active.closest('.slot-day-card');
    show(day);
    summary.textContent = 'Selected time · ' + day.querySelector('span').textContent + ' at ' + active.textContent;
    if (target) target.value = valueOf(active);
    else remember(key, [doctor, valueOf(active), Date.now() + 900000].join('|'));
  };
  show(entries[0]?.closest('.slot-day-card') || days[0]);
  mark(selected);
  if (target && choice && !selected) target.value = '';
  if (!entries.length) summary.textContent = 'No open times in this schedule. Try another doctor.';
  else if (choice && !selected && !target?.value) summary.textContent = 'That time is no longer listed. Choose another open time.';
  if (target) {
    remember(key, null);
    target.addEventListener('change', () => mark(entries.find(entry => valueOf(entry) === target.value)));
  }
  entries.forEach(entry => entry.addEventListener('click', event => {
    event.preventDefault();
    mark(entry);
    if (target) target.dispatchEvent(new Event('change', {bubbles: true}));
    else {
      summary.tabIndex = -1;
      summary.focus();
      summary.scrollIntoView({block: 'center'});
    }
  }));
};

const initRooms = () => {
  const filters = document.querySelector('.room-filters');
  const rooms = [...document.querySelectorAll('[data-state][data-type]')];
  if (!filters || !rooms.length) return;
  filters.hidden = false;
  const type = filters.querySelector('select');
  const buttons = filters.querySelectorAll('button');
  let status = '';
  const update = () => {
    let count = 0;
    rooms.forEach(room => {
      room.hidden = Boolean((status && room.dataset.state !== status) || (type.value && room.dataset.type !== type.value));
      if (!room.hidden) count++;
    });
    document.querySelector('[data-room-count]').textContent = count + (count === 1 ? ' room' : ' rooms');
    document.querySelector('[data-no-rooms]').hidden = count > 0;
  };
  buttons.forEach(button => button.addEventListener('click', () => {
    status = button.dataset.roomFilter;
    buttons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    update();
  }));
  type.addEventListener('change', update);
  update();
};

const initWorkspace = () => {
  const root = document.querySelector('[data-workspace]');
  if (!root) return;
  const panes = [...root.querySelectorAll('[data-pane]')];
  const links = [...root.querySelectorAll('.workspace-rail-nav a')];
  const toolbar = root.querySelector('.admin-filter-toolbar');
  const rail = root.querySelector('.workspace-rail');
  const switcher = document.createElement('button');
  switcher.type = 'button';
  switcher.className = 'section-switch';
  switcher.setAttribute('aria-expanded', 'false');
  switcher.setAttribute('aria-controls', 'section-list');
  rail.querySelector('nav').id = 'section-list';
  rail.prepend(switcher);
  const expand = open => switcher.setAttribute('aria-expanded', String(open));
  switcher.addEventListener('click', () => expand(switcher.getAttribute('aria-expanded') !== 'true'));
  rail.addEventListener('keydown', event => {
    if (event.key === 'Escape' && switcher.offsetWidth) {
      expand(false);
      switcher.focus();
    }
  });
  const filters = {
    'doctor-accounts': ['doctor_search', 'department_filter'],
    'admin-settings': ['patient_search'],
    'admin-patients': ['appointment_search', 'appointment_status'],
    'admin-requests': ['request_status']
  };
  const destinations = {
    create_doctor: 'doctor-accounts', create_department: 'department-admin',
    create_room: 'facility-admin', save_settings: 'system-settings'
  };
  const key = 'clinic-operation';
  const previous = recall(key);
  remember(key, null);
  root.addEventListener('submit', event => {
    const action = event.target.elements.namedItem('action')?.value;
    if (destinations[action]) remember(key, destinations[action]);
  });
  const actions = root.querySelector('[data-desk-actions]');
  const caption = root.querySelector('[data-desk-caption]');
  const deskSections = {
    'admin-overview': [caption?.textContent, ['View reports','/dashboard/operations/reports/'], ['Open reception','/dashboard/operations/reception/']],
    'admin-requests': ['Review clinician applications and account sign-ins.', ['Account activity','#account-log']],
    'doctor-accounts': ['Find a clinician or manage their profile and availability.', ['Applications','#admin-requests'], ['Add doctor','#create-doctor']],
    'department-admin': ['Manage specialties and their clinical teams.', ['Add department','#add-department']],
    'admin-settings': ['Find a patient to review their visits, care team and invoices.', ['Open reception','/dashboard/operations/reception/']],
    'admin-patients': ['Search the schedule by patient, clinician or department.', ['View queue','/dashboard/operations/reception/']],
    'facility-admin': ['Track room availability and inpatient stays.', ['Admissions','#active-admissions'], ['Add room','#add-room']],
    'admin-clinical': ['Review visit notes, attachments and prescribed items.', ['Prescriptions','#clinical-prescriptions']],
    'admin-billing': ['Track outstanding invoices and payments received.', ['Payment history','#payment-history'], ['Reports','/dashboard/operations/reports/']],
    'system-settings': ['Update public contact details and appointment timing.']
  };
  function updateDesk(id) {
    if (!actions || !deskSections[id]) return;
    const [summary,...links] = deskSections[id];
    caption.textContent = summary;
    actions.hidden = !links.length;
    actions.replaceChildren(...links.map(([label,href],index) => {
      const a = document.createElement('a');
      a.className = 'btn ' + (index === links.length - 1 ? 'primary' : 'ghost');
      a.textContent = label;
      a.href = href;
      return a;
    }));
    document.title = root.querySelector('[data-work-title]').textContent + ' | Administration';
  }
  const clinicalActions = root.querySelector('[data-clinic-actions]');
  const clinicalCaption = root.querySelector('[data-clinic-caption]');
  const chartFocus = root.querySelector('[data-chart-focus]');
  const clinicSections = {
    'doctor-overview': [clinicalCaption?.textContent, null, ['Open reception', '/dashboard/operations/reception/']],
    'doctor-queue': ['Confirm requests and manage scheduled visits across all dates.', 'Patient, email or reason', ['Open reception','/dashboard/operations/reception/']],
    'doctor-history': ['Review completed and cancelled visits.', 'Patient, email or reason', ['Appointments','#doctor-queue']],
    'doctor-people': ['Patients linked to your appointments.', 'Name, email or phone'],
    'doctor-records': ['Review visit notes and attached reports.', 'Patient, diagnosis or notes', ['New record','#new-record']],
    'doctor-prescriptions': ['Review medicines and download prescription documents.', 'Patient, medicine or notes', ['New prescription','#new-prescription']],
    'doctor-profile': ['Manage your contact information and clinic hours.', null, ['View directory','/doctors/']]
  };
  function updateClinic(id,search) {
    if (!clinicalActions || !clinicSections[id]) return;
    const [summary,placeholder,action] = clinicSections[id];
    clinicalCaption.textContent = summary;
    clinicalActions.hidden = !action;
    const primary = clinicalActions.querySelector('.primary');
    const quick = clinicalActions.querySelector('.ghost');
    if (action) {
      primary.textContent = action[0];
      primary.href = action[1];
    }
    const focused = chartFocus && ['doctor-history','doctor-records','doctor-prescriptions'].includes(id);
    if (chartFocus) {
      chartFocus.hidden = !focused;
      chartFocus.querySelector('[data-clear-patient]').hash = id;
      search.querySelector('[name=care_patient]').disabled = !focused;
    }
    quick.hidden = id !== 'doctor-overview';
    search.hidden = !placeholder;
    if (placeholder) {
      search.querySelector('label').textContent = 'Search ' + root.querySelector('h1').textContent.toLowerCase();
      search.querySelector('[name=dashboard_search]').placeholder = placeholder;
    }
    document.title = root.querySelector('h1').textContent + ' | Clinical workspace';
  }
  const myCaption = root.querySelector('[data-my-caption]');
  const mySections = {
    'patient-overview': myCaption?.textContent,
    'patient-appointments': 'Check your requests, upcoming visits and past appointments.',
    'patient-team': 'Find clinic hours and book a return visit.',
    'patient-records': 'Review your diagnoses and download attached reports.',
    'patient-prescriptions': 'Find medicines by visit and download your prescriptions.',
    'patient-billing': 'Check your remaining balance and download invoices.',
    'patient-profile': 'Keep your contact, emergency and insurance details up to date.'
  };
  const activate = (first = false) => {
    const invalid = first && root.querySelector('.field-error, .form-error, [aria-invalid=true]');
    const redirect = first && document.querySelector('.flash-success') && previous;
    const anchor = document.getElementById(location.hash.slice(1));
    const target = invalid || (redirect && document.getElementById(redirect)) || anchor;
    const pane = target?.closest('[data-pane]') || panes[0];
    const editor = target?.closest('details');
    if (editor) editor.open = true;
    if (invalid || redirect) history.replaceState(null, '', '#' + pane.id);
    panes.forEach(section => { section.hidden = section !== pane; });
    const current = links.find(link => link.hash === location.hash) || links.find(link => link.hash === '#' + pane.id);
    links.forEach(link => {
      if (link === current) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
    switcher.textContent = 'Section · ' + current.textContent.trim();
    expand(false);
    const heading = root.querySelector('[data-work-title]');
    if (heading && current) heading.textContent = current.textContent.trim();
    if (myCaption) {
      myCaption.textContent = mySections[pane.id];
      document.title = heading.textContent + ' | My care';
    }
    updateDesk(pane.id);
    const search = root.querySelector('.filter-grid-simple');
    if (search) search.hidden = pane.id === 'doctor-profile';
    updateClinic(pane.id, search);
    if (toolbar) {
      const names = filters[pane.id] || [];
      toolbar.hidden = !names.length;
      toolbar.querySelectorAll('.field').forEach(field => {
        const control = field.querySelector('input, select');
        field.hidden = !names.includes(control.name);
        control.disabled = field.hidden;
      });
      toolbar.querySelector('a').hash = pane.id;
    }
    root.querySelectorAll('form[method=get]').forEach(form => {
      form.action = location.pathname + '#' + pane.id;
      const reset = form.querySelector('.filter-actions a');
      if (reset) reset.hash = pane.id;
    });
    if (!first && switcher.offsetWidth && !editor && target === pane) {
      switcher.focus({preventScroll: true});
      rail.scrollIntoView({block: 'start'});
      return;
    }
    if (invalid) invalid.scrollIntoView({block: 'center'});
    else if (!first || (anchor && !document.querySelector('.flash'))) {
      const top = target === pane ? root.querySelector('.workspace-stage') : target;
      (top || pane).scrollIntoView({block: 'start'});
    }
  };
  activate(true);
  window.addEventListener('hashchange', () => activate());
  root.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    if (link && link.hash === location.hash) activate();
  });
};

const flash = document.querySelector('.flash');
if (flash) {
  let timer;
  const pause = () => clearTimeout(timer);
  const dismiss = () => {
    pause();
    document.removeEventListener('visibilitychange', schedule);
    flash.remove();
  };
  const schedule = () => {
    pause();
    if (!document.hidden && !flash.matches(':hover,:focus-within')) {
      timer = setTimeout(dismiss, 9000);
    }
  };
  flash.querySelector('button').addEventListener('click', dismiss);
  if (flash.classList.contains('flash-success')) {
    flash.addEventListener('pointerenter', pause);
    flash.addEventListener('pointerleave', schedule);
    flash.addEventListener('focusin', pause);
    flash.addEventListener('focusout', () => queueMicrotask(schedule));
    document.addEventListener('visibilitychange', schedule);
    schedule();
  }
}
document.addEventListener('invalid', event => {
  const details = event.target.closest('details');
  if (details) details.open = true;
}, true);
initWorkspace();
initRooms();
initNavigation();
initFields();
initForms();
initAuthTabs();
initSlotPicker();

function setupChoice(buttons, select) {
  if (!buttons.length) return;
  const group = buttons[0].closest('.view-choices');
  group.hidden = false;
  for (const button of buttons) {
    button.addEventListener('click', () => {
      buttons.forEach(node => node.setAttribute('aria-pressed', String(node === button)));
      select(button);
    });
  }
}

function setupDirectory() {
  const directory = document.querySelector('.directory');
  if (directory && directory.querySelector('.consultant')) {
    setupChoice(document.querySelectorAll('[data-layout]'), button => {
      directory.dataset.view = button.dataset.layout;
    });
  }
  const filter = document.querySelector('[data-dept-search]');
  if (!filter) return;
  filter.closest('.department-tools').hidden = false;
  const cards = [...document.querySelectorAll('.specialties .service')];
  const update = () => {
    let count = 0;
    const query = filter.value.trim().toLowerCase();
    for (const card of cards) {
      card.hidden = ![card.querySelector('h2'), card.querySelector('p')].some(node =>
        node.textContent.toLowerCase().includes(query));
      if (!card.hidden) count++;
    }
    document.querySelector('[data-dept-total]').textContent = count + (count === 1 ? ' department' : ' departments');
    document.querySelector('[data-dept-empty]').hidden = count !== 0;
  };
  filter.addEventListener('input', update);
  update();
}

function setupQueue() {
  const queue = document.querySelector('#doctor-queue');
  if (!queue) return;
  const [pending, confirmed] = queue.querySelectorAll('.ledger');
  queue.querySelector('.queue-bar').hidden = false;
  if (!pending.querySelector('td[data-label]') && confirmed.querySelector('td[data-label]')) {
    queue.append(pending);
  }
  setupChoice(queue.querySelectorAll('[data-queue]'), button => {
    pending.hidden = button.dataset.queue === 'confirmed';
    confirmed.hidden = button.dataset.queue === 'pending';
  });
}

function renderDistribution() {
  const ring = document.querySelector('.donut');
  if (!ring) return;
  const rows = [...document.querySelectorAll('.legend [data-share]')];
  const counts = rows.map(row => Number(row.dataset.share));
  const total = counts.reduce((a, b) => a + b, 0);
  if (!total) return;
  let end = 0;
  const arcs = rows.map((row, index) => {
    const start = end;
    end += 360 * counts[index] / total;
    const color = getComputedStyle(row).getPropertyValue('--series');
    return color + ' ' + start + 'deg ' + end + 'deg';
  });
  ring.style.background = 'conic-gradient(' + arcs.join(',') + ')';
}

const stepNav = document.querySelector('.step-nav');
if (stepNav) {
  document.querySelectorAll('.application fieldset').forEach((fieldset, index) => {
    const link = document.createElement('a');
    link.href = '#' + fieldset.id;
    link.textContent = (index + 1) + '. ' + fieldset.querySelector('legend').textContent;
    stepNav.append(link);
  });
  stepNav.hidden = false;
}
setupDirectory();
setupQueue();
renderDistribution();

// Keep navigation scoped to sections the server rendered for this account.
function setupWorkspaceTools() {
  const rail = document.querySelector('.workspace-rail');
  const dialog = document.querySelector('.jump-menu');
  const trigger = document.querySelector('.jump-open');
  if (!rail || !dialog || !trigger) return;
  const input = dialog.querySelector('input');
  const results = dialog.querySelector('nav');
  const links = [...rail.querySelectorAll('nav a')];
  for (const source of links) {
    const link = source.cloneNode(true);
    link.removeAttribute('aria-current');
    link.addEventListener('click', event => {
      event.preventDefault();
      dialog.close();
      source.click();
      const section = document.getElementById(source.hash.slice(1));
      section.tabIndex = -1;
      requestAnimationFrame(() => section.focus({ preventScroll:true }));
    });
    results.append(link);
  }
  function filter() {
    const query = input.value.trim().toLowerCase();
    for (const link of results.children) link.hidden = !link.textContent.toLowerCase().includes(query);
    dialog.querySelector('p').hidden = !!results.querySelector('a:not([hidden])');
  }
  function open() {
    if (document.querySelector('dialog[open]')) return;
    input.value = '';
    filter();
    dialog.showModal();
  }
  trigger.hidden = false;
  trigger.addEventListener('click', open);
  dialog.querySelector('button').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
  input.addEventListener('input', filter);
  dialog.addEventListener('keydown', event => {
    const visible = [...results.querySelectorAll('a:not([hidden])')];
    if (event.key === 'Enter' && event.target === input) visible[0]?.click();
    if (!['ArrowUp','ArrowDown'].includes(event.key) || !visible.length) return;
    event.preventDefault();
    const index = visible.indexOf(event.target);
    const next = index + (event.key === 'ArrowDown' ? 1 : -1);
    if (index >= 0 && (next < 0 || next >= visible.length)) input.focus();
    else visible[index < 0 ? (next === 0 ? 0 : visible.length - 1) : next].focus();
  });
  document.addEventListener('keydown', event => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      open();
    }
  });
  document.querySelectorAll('[data-jump]').forEach(card => {
    card.addEventListener('click', () => document.querySelector('[data-queue="' + card.dataset.jump + '"]')?.click());
  });
}

function setupProgress() {
  const progress = document.querySelector('.application-progress');
  if (progress) {
    const form = document.querySelector('.application form');
    const meter = progress.querySelector('progress');
    const fields = [...form.querySelectorAll('input[required],textarea[required],select[required]')];
    const complete = field => field.value.trim() && field.validity.valid;
    const update = () => {
      meter.value = fields.filter(complete).length;
      progress.querySelector('output').textContent = meter.value + ' / ' + fields.length;
      for (const link of stepNav.children) {
        const group = document.getElementById(link.hash.slice(1));
        const required = fields.filter(field => group.contains(field));
        link.classList.toggle('ready', required.length > 0 && required.every(complete));
      }
    };
    if (fields.length) {
      meter.max = fields.length;
      progress.hidden = false;
      form.addEventListener('input', update);
      update();
    }
  }
  const track = document.querySelector('.booking-track');
  if (track) {
    const doctor = document.querySelector('[data-doctor-picker]');
    const slot = document.querySelector('[data-slot-target]');
    const update = () => {
      const current = !doctor?.value ? 0 : slot?.value ? 2 : 1;
      [...track.children].forEach((node, index) => {
        if (index === current) node.setAttribute('aria-current','step');
        else node.removeAttribute('aria-current');
        node.classList.toggle('done', index < current);
      });
    };
    slot?.addEventListener('change',update);
    update();
  }
  const otp = document.querySelector('.reset-card input[name$="-otp"]');
  if (otp) {
    otp.autocomplete = 'one-time-code';
    otp.inputMode = 'numeric';
  }
}

// Slide the selection independently of the labels, even when widths differ.
function setupMotion() {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  if (!Element.prototype.animate) return;
  for (const group of document.querySelectorAll('.tab-toggle,.view-choices,.workspace-rail-nav,.cover-tabs')) {
    const indicator = document.createElement('span');
    indicator.className = 'selection-ink';
    indicator.setAttribute('aria-hidden','true');
    group.prepend(indicator);
    const align = () => {
      const active = group.querySelector('[aria-current],[aria-pressed="true"]');
      if (!active?.offsetWidth) return;
      indicator.style.transform = 'translate(' + active.offsetLeft + 'px,' + active.offsetTop + 'px)';
      indicator.style.width = active.offsetWidth + 'px';
      indicator.style.height = active.offsetHeight + 'px';
      group.classList.add('with-ink');
    };
    new MutationObserver(align).observe(group,{subtree:true,attributes:true,attributeFilter:['aria-current','aria-pressed']});
    const resize = new ResizeObserver(align);
    resize.observe(group);
    group.querySelectorAll('a,button').forEach(item => resize.observe(item));
    align();
  }
  const reveal = nodes => {
    if (reduced.matches) return;
    [...nodes].filter(node => node.offsetWidth).slice(0,10).forEach((node,i) => {
      node.animate([{opacity:.55,translate:'0 8px'},{opacity:1,translate:'0 0'}],
        {duration:300,delay:i*32,easing:'cubic-bezier(.2,.7,.25,1)'});
    });
  };
  reveal(document.querySelectorAll('.catalog > article,.stat-card,.shortcuts > a'));
  document.addEventListener('click', event => {
    if (event.target.closest('[data-layout],[data-room-filter],[data-queue],[data-auth-tab],.dates button')) {
      reveal(document.querySelectorAll('.catalog > article,.tab-panel.is-active,.slot-day-card,#doctor-queue .ledger'));
    }
  });
  window.addEventListener('hashchange', () => reveal(document.querySelectorAll('[data-pane]:not([hidden]) > .sheet')));
}
setupWorkspaceTools();
setupProgress();

// A single entrance for editorial sections, with no hidden content before JavaScript.
if ('IntersectionObserver' in window && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const enter = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
      if (!isIntersecting) continue;
      enter.unobserve(target);
      target.animate([{opacity:.55, transform:'translateY(12px)'}, {opacity:1, transform:'none'}],
        {duration:420, easing:'cubic-bezier(.2,.75,.25,1)'});
    }
  }, {threshold:.08});
  document.querySelectorAll('[data-enter]').forEach(node => enter.observe(node));
}
setupMotion();
