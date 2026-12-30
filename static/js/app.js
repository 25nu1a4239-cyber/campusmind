function renderPlot(target, figure) {
  const element = document.getElementById(target);
  if (!element || !window.Plotly) return;
  Plotly.newPlot(element, figure.data, figure.layout, {displayModeBar: false, responsive: true});
}

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;

const aiChatForm = document.querySelector('.chat-input-form');
if (aiChatForm) {
  aiChatForm.addEventListener('submit', (event) => {
    const button = event.submitter;
    if (!button) return;
    button.classList.add('is-loading');
    button.disabled = true;
  });
}

document.querySelectorAll('[data-profile-menu]').forEach((menu) => {
  const toggle = menu.querySelector('[data-profile-toggle]');
  const panel = menu.querySelector('[data-profile-panel]');
  if (!toggle || !panel) return;
  toggle.addEventListener('click', (event) => {
    event.stopPropagation();
    const isOpen = !panel.hidden;
    panel.hidden = isOpen;
    toggle.setAttribute('aria-expanded', String(!isOpen));
  });
  document.addEventListener('click', (event) => {
    if (!menu.contains(event.target)) {
      panel.hidden = true;
      toggle.setAttribute('aria-expanded', 'false');
    }
  });
});

document.addEventListener('change', (event) => {
  if (event.target.matches('.plan-item input')) {
    event.target.closest('.plan-item').classList.toggle('completed', event.target.checked);
  }
  if (event.target.matches('[data-task-url]')) {
    const checkbox = event.target;
    const card = checkbox.closest('[data-task-card]');
    fetch(checkbox.dataset.taskUrl, {
      method: 'POST',
      headers: {'Content-Type': 'application/json', 'Accept': 'application/json', 'X-CSRFToken': csrfToken},
      body: JSON.stringify({completed: checkbox.checked})
    }).then((response) => {
      if (!response.ok) throw new Error('Could not save task');
      return response.json();
    }).then((data) => {
      card.classList.toggle('completed', data.completed);
      document.getElementById('study-progress-count').textContent = `${data.completed_tasks} / ${data.total_tasks}`;
      document.getElementById('study-progress-fill').style.width = `${data.total_tasks ? (data.completed_tasks / data.total_tasks) * 100 : 0}%`;
    }).catch(() => {
      checkbox.checked = !checkbox.checked;
    });
  }
});

const explainButton = document.getElementById('ai-explain-button');
if (explainButton) {
  explainButton.addEventListener('click', async () => {
    const panel = document.getElementById('ai-explanation-panel');
    const summary = document.getElementById('ai-explanation-summary');
    const risk = document.getElementById('ai-explanation-risk');
    const factors = document.getElementById('ai-main-factors');
    const actions = document.getElementById('ai-recommended-actions');
    explainButton.disabled = true;
    explainButton.classList.add('is-loading');
    explainButton.textContent = 'Loading explanation...';
    try {
      const response = await fetch(explainButton.dataset.explanationUrl, {headers: {'Accept': 'application/json'}});
      if (!response.ok) throw new Error('Explanation unavailable');
      const data = await response.json();
      summary.textContent = `${data.explanation} Risk score: ${data.risk_score}/100.`;
      risk.textContent = `${data.risk_level} risk · ${data.risk_score}/100`;
      risk.className = `pill pill-${data.risk_level.toLowerCase() === 'high' ? 'high' : data.risk_level.toLowerCase() === 'low' ? 'low' : 'watch'}`;
      factors.replaceChildren(...data.main_factors.map((factor) => {
        const item = document.createElement('li');
        const name = document.createElement('strong');
        const detail = document.createElement('span');
        name.textContent = factor.name;
        detail.textContent = factor.detail;
        item.append(name, detail);
        return item;
      }));
      actions.replaceChildren(...data.recommended_actions.map((action) => {
        const item = document.createElement('li');
        item.textContent = action;
        return item;
      }));
      document.getElementById('ai-explanation-disclaimer').textContent = data.disclaimer;
      panel.classList.remove('d-none');
      panel.scrollIntoView({behavior: 'smooth', block: 'start'});
    } catch (error) {
      panel.classList.remove('d-none');
      summary.textContent = 'The explanation could not be loaded right now. Please try again.';
    } finally {
      explainButton.classList.remove('is-loading');
      explainButton.disabled = false;
      explainButton.textContent = '✨ AI Explain This';
    }
  });
}
