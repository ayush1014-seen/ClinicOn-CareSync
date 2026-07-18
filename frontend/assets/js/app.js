const animateOnScroll = () => {
  const nodes = document.querySelectorAll('[data-animate]');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  if (reducedMotion) {
    nodes.forEach((node) => node.classList.add('in'));
    return;
  }

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('in');
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.18 }
  );

  nodes.forEach((node, index) => {
    node.style.transitionDelay = `${index * 55}ms`;
    observer.observe(node);
  });
};

const initAuthTabs = () => {
  const buttons = document.querySelectorAll('[data-auth-tab]');
  const panels = document.querySelectorAll('[data-auth-panel]');
  if (!buttons.length || !panels.length) return;

  const activate = (name) => {
    buttons.forEach((button) => {
      button.classList.toggle('is-active', button.dataset.authTab === name);
    });
    panels.forEach((panel) => {
      panel.classList.toggle('is-active', panel.dataset.authPanel === name);
    });
  };

  buttons.forEach((button) => {
    button.addEventListener('click', () => activate(button.dataset.authTab));
  });
};

const initCountUps = () => {
  const counters = document.querySelectorAll('[data-countup]');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  counters.forEach((counter) => {
    const target = Number(counter.dataset.countup);
    if (!Number.isFinite(target)) return;

    if (reducedMotion) {
      counter.textContent = target;
      return;
    }

    let started = false;
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting || started) return;
          started = true;
          const duration = 1100;
          const startedAt = performance.now();

          const tick = (now) => {
            const progress = Math.min((now - startedAt) / duration, 1);
            counter.textContent = Math.round(target * progress);
            if (progress < 1) {
              requestAnimationFrame(tick);
            }
          };

          requestAnimationFrame(tick);
          observer.unobserve(counter);
        });
      },
      { threshold: 0.55 }
    );

    observer.observe(counter);
  });
};

const initVisualTilt = () => {
  const visual = document.querySelector('.hero-visual');
  if (!visual) return;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reducedMotion) return;

  visual.addEventListener('mousemove', (event) => {
    const rect = visual.getBoundingClientRect();
    const offsetX = event.clientX - rect.left;
    const offsetY = event.clientY - rect.top;
    const rotateY = ((offsetX / rect.width) - 0.5) * 4;
    const rotateX = ((offsetY / rect.height) - 0.5) * -4;
    visual.style.transform = `perspective(1200px) rotateX(${rotateX}deg) rotateY(${rotateY}deg)`;
  });

  visual.addEventListener('mouseleave', () => {
    visual.style.transform = 'perspective(1200px) rotateX(0deg) rotateY(0deg)';
  });
};

const initHeaderState = () => {
  const header = document.querySelector('.topbar');
  if (!header) return;

  const syncState = () => {
    header.classList.toggle('scrolled', window.scrollY > 12);
  };

  syncState();
  window.addEventListener('scroll', syncState, { passive: true });
};

const initNavToggle = () => {
  const nav = document.querySelector('[data-nav-root]');
  const toggle = document.querySelector('[data-nav-toggle]');
  const links = document.querySelectorAll('[data-nav-link]');
  if (!nav || !toggle) return;

  const closeMenu = () => {
    nav.classList.remove('is-open');
    toggle.setAttribute('aria-expanded', 'false');
    nav.querySelectorAll('details[open]').forEach((item) => item.removeAttribute('open'));
  };

  const openMenu = () => {
    nav.classList.add('is-open');
    toggle.setAttribute('aria-expanded', 'true');
  };

  toggle.addEventListener('click', () => {
    if (nav.classList.contains('is-open')) {
      closeMenu();
    } else {
      openMenu();
    }
  });

  links.forEach((link) => {
    link.addEventListener('click', () => {
      if (window.innerWidth <= 920) {
        closeMenu();
      }
    });
  });

  window.addEventListener('resize', () => {
    if (window.innerWidth > 920) {
      closeMenu();
    }
  });

  document.addEventListener('click', (event) => {
    nav.querySelectorAll('.nav-dropdown[open]').forEach((item) => {
      if (!item.contains(event.target)) {
        item.removeAttribute('open');
      }
    });
  });
};

const initActiveNav = () => {
  const navLinks = Array.from(document.querySelectorAll('[data-nav-link]'));
  if (!navLinks.length) return;

  const currentPath = window.location.pathname.replace(/\/$/, '') || '/';
  const trackedSections = navLinks
    .map((link) => {
      const url = new URL(link.href, window.location.origin);
      const linkPath = url.pathname.replace(/\/$/, '') || '/';
      const sectionId = url.hash.replace('#', '');
      if (!sectionId || linkPath !== currentPath) return null;
      const section = document.getElementById(sectionId);
      if (!section) return null;
      return { link, section };
    })
    .filter(Boolean);

  const markPathLinks = () => {
    navLinks.forEach((link) => {
      const url = new URL(link.href, window.location.origin);
      const linkPath = url.pathname.replace(/\/$/, '') || '/';
      if (!url.hash && linkPath === currentPath) {
        link.classList.add('is-current');
      }
    });
  };

  if (!trackedSections.length) {
    markPathLinks();
    return;
  }

  const activate = (activeId) => {
    navLinks.forEach((link) => link.classList.remove('is-current'));
    trackedSections.forEach(({ link, section }) => {
      link.classList.toggle('is-current', section.id === activeId);
    });
  };

  const syncActiveSection = () => {
    let activeId = trackedSections[0].section.id;
    trackedSections.forEach(({ section }) => {
      if (section.getBoundingClientRect().top <= 160) {
        activeId = section.id;
      }
    });
    activate(activeId);
  };

  syncActiveSection();
  window.addEventListener('scroll', syncActiveSection, { passive: true });
};




const initSlotPicker = () => {
  const target = document.querySelector('[data-slot-target]');
  const slotButtons = document.querySelectorAll('[data-slot-value]');
  const doctorPicker = document.querySelector('[data-doctor-picker]');

  if (doctorPicker) {
    doctorPicker.addEventListener('change', () => {
      if (!doctorPicker.value) return;
      const nextUrl = new URL(window.location.href);
      nextUrl.searchParams.set('doctor', doctorPicker.value);
      nextUrl.hash = 'booking-zone';
      window.location.href = nextUrl.toString();
    });
  }

  if (!target || !slotButtons.length) return;

  slotButtons.forEach((button) => {
    button.addEventListener('click', () => {
      slotButtons.forEach((node) => node.classList.remove('is-selected'));
      button.classList.add('is-selected');
      target.value = button.dataset.slotValue;
      target.dispatchEvent(new Event('change', { bubbles: true }));
      target.focus();
    });
  });
};


window.addEventListener('load', () => {
  animateOnScroll();
  initAuthTabs();
  initCountUps();
  initVisualTilt();
  initHeaderState();
  initNavToggle();
  initActiveNav();
  initSlotPicker();
});
