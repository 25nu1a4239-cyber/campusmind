(function () {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const formatCounterValue = (value, decimals = 0) => {
    const safeDecimals = Number.isInteger(value) ? 0 : Math.max(1, decimals || 1);
    return new Intl.NumberFormat('en-US', {
      minimumFractionDigits: safeDecimals,
      maximumFractionDigits: safeDecimals
    }).format(value);
  };

  const extractAnimatedNumber = (value) => {
    if (typeof value !== 'string') return null;
    const text = value.trim();
    if (!text || !/[\d]/.test(text)) return null;

    const match = text.match(/[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?/);
    if (!match) return null;

    const index = text.indexOf(match[0]);
    if (index === -1) return null;

    const before = text[index - 1];
    const after = text[index + match[0].length];
    if ((before && /[A-Za-z]/.test(before)) || (after && /[A-Za-z]/.test(after))) return null;

    const numericText = match[0].replace(/%$/, '').replace(/,/g, '');
    const number = Number(numericText);
    const suffix = text.slice(index + match[0].length);
    const decimals = numericText.includes('.') ? numericText.split('.')[1].length : 0;

    if (!Number.isFinite(number)) return null;
    return { value: number, suffix, decimals, finalText: text };
  };

  const getTargetNumberMetadata = (node) => {
    if (!node) return null;

    const datasetTarget = node.dataset && node.dataset.target;
    if (datasetTarget !== undefined && datasetTarget !== '' && Number.isFinite(Number(datasetTarget))) {
      const parsedValue = Number(datasetTarget);
      const suffix = node.dataset.suffix || '';
      const decimals = Number(node.dataset.decimals || 0);
      return {
        value: parsedValue,
        suffix,
        decimals,
        finalText: `${formatCounterValue(parsedValue, decimals)}${suffix}`
      };
    }

    return extractAnimatedNumber(node.textContent || '');
  };

  const counterFinalText = new WeakMap();
  const counterAnimationRuns = new WeakMap();

  const animateCounter = (element, targetValue, suffix = '', decimals = 0, finalText = null) => {
    const startValue = 0;
    const duration = reduceMotion ? 0 : 1600;
    const start = performance.now();
    const runId = (counterAnimationRuns.get(element) || 0) + 1;
    counterAnimationRuns.set(element, runId);

    const tick = (now) => {
      if (counterAnimationRuns.get(element) !== runId) return;
      const progress = Math.min((now - start) / duration, 1);
      const currentValue = decimals === 0 && Math.abs(targetValue) <= 100
        ? Math.trunc(startValue + (targetValue - startValue) * progress)
        : startValue + (targetValue - startValue) * (1 - Math.pow(1 - progress, 4));
      element.textContent = `${formatCounterValue(currentValue, decimals)}${suffix}`;
      if (progress < 1) {
        requestAnimationFrame(tick);
      } else {
        element.textContent = finalText || `${formatCounterValue(targetValue, decimals)}${suffix}`;
      }
    };

    if (duration === 0) {
      element.textContent = finalText || `${formatCounterValue(targetValue, decimals)}${suffix}`;
      return;
    }

    requestAnimationFrame(tick);
  };

  let counterObserver;

  const bindCounterAnimations = () => {
    const nodes = document.querySelectorAll([
      '.animated-number',
      '.metric-card strong',
      '.dashboard-metric strong',
      '.admin-metric strong',
      '.faculty-metric strong',
      '.pulse-metric-card strong',
      '.warning-summary strong',
      '.command-metric strong',
      '.command-score',
      '.workload-stat strong',
      '.workload-breakdown strong',
      '.profile-stat strong',
      '.state-card strong',
      '.health-score strong',
      '.readiness-score strong',
      '.metric-box strong',
      '.campus-pulse-shell strong',
      '.pulse-card strong',
      '.intervention-summary-grid strong',
      '.report-score-grid b',
      '.evaluator-summary-stats strong',
      '.score-components b',
      '.score-distribution > div strong',
      '.planner-context b',
      '.study-progress > strong',
      '.weekly-row strong',
      '.learning-score-row b',
      '.profile-subject b',
      '.skill-status b',
      '.alert-values strong',
      '.impact b',
      '.report-hero strong',
      '.metric-value',
      '.stat-value',
      '.score-value',
      '.big-number',
      '.risk-number-high',
      '.risk-number-medium',
      '.risk-number-low',
      '.scope-badge',
      '.kpi-value',
      '.count-value',
      '.number-value',
      '.progress-label',
      '[data-count-value]',
      '[data-animate-number]'
    ].join(', '));

    nodes.forEach((node) => {
      const extracted = getTargetNumberMetadata(node);
      if (!extracted) return;

      const { value, suffix, decimals, finalText } = extracted;
      const target = String(value);
      if (node.dataset.countAnimated === 'true' && node.dataset.countTarget === target) return;

      node.dataset.countAnimated = 'true';
      node.dataset.countTarget = target;
      node.dataset.countStarted = 'false';
      node.dataset.target = String(value);
      node.dataset.suffix = suffix;
      node.dataset.decimals = String(decimals);
      counterFinalText.set(node, finalText);
      node.textContent = `${formatCounterValue(0, decimals)}${suffix}`;
      if (reduceMotion || !counterObserver) {
        node.dataset.countStarted = 'true';
        animateCounter(node, value, suffix, decimals, finalText);
      } else {
        counterObserver.observe(node);
      }
    });
  };

  const observeCounters = () => {
    if (!document.body) return;
    if (reduceMotion || !('IntersectionObserver' in window)) return;
    counterObserver = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const node = entry.target;
        counterObserver.unobserve(node);
        if (node.dataset.countStarted === 'true') return;
        node.dataset.countStarted = 'true';
        animateCounter(
          node,
          Number(node.dataset.countTarget),
          node.dataset.suffix || '',
          Number(node.dataset.decimals || 0),
          counterFinalText.get(node)
        );
      });
    }, { threshold: 0.1, rootMargin: '0px 0px -20px 0px' });
  };

  const bindProgressBarAnimations = () => {
    const bars = document.querySelectorAll([
      '.metric-bar i',
      '.study-progress-bar i',
      '.weekly-track i',
      '.learning-bar i',
      '.interview-progress i',
      '.bar i',
      '.risk-factor i',
      '.progress .progress-bar',
      '.score-distribution i > b'
    ].join(', '));

    bars.forEach((bar) => {
      if (bar.dataset.progressAnimated === 'true') return;
      const rawValue = bar.style.width || bar.getAttribute('style') || '';
      const widthMatch = rawValue.match(/(\d+(?:\.\d+)?)%/);
      if (!widthMatch) return;
      const targetWidth = `${widthMatch[1]}%`;
      bar.dataset.progressAnimated = 'true';
      bar.style.width = '0%';
      requestAnimationFrame(() => {
        bar.style.width = targetWidth;
      });
    });
  };

  let revealObserver;
  const revealSelector = [
    '.surface',
    '.panel',
    '.card',
    '.metric-card',
    '.pulse-card',
    '.activity-row',
    '.recommendation',
    '.history-row',
    '.weekly-row',
    '.risk-factor',
    '.score-distribution > div',
    '.warning-alert',
    '.class-card',
    '.profile-stat',
    '.live-stat',
    '.evaluator-assignment-row',
    '.report-score-grid > div',
    '.dashboard-metric',
    '.admin-metric',
    '.faculty-metric',
    '.pulse-metric-card',
    '.warning-summary',
    '.command-metric',
    '.workload-stat',
    '.intervention-summary-grid > *',
    '.state-card > div',
    '.career-skill-panel',
    '.feedback-snapshot-grid > div',
    '.personal-plan-task',
    '.question-card',
    '.chat-message',
    '.feature-card',
    '.library-card',
    '.analytics-card',
    '.notification-card',
    '.assignment-card',
    '.table-responsive',
    '.score-components > div',
    '.prompt-panel',
    '.recommendation-box',
    '.context-panel',
    '.report-panel',
    '.roadmap-card'
  ].join(', ');

  const bindRevealAnimations = () => {
    const targets = document.querySelectorAll(revealSelector);

    if (reduceMotion || !('IntersectionObserver' in window)) {
      targets.forEach((target) => target.classList.add('is-visible'));
      return;
    }

    if (!revealObserver) {
      revealObserver = new IntersectionObserver((entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add('is-visible');
          revealObserver.unobserve(entry.target);
        });
      }, { threshold: 0.1, rootMargin: '0px 0px -24px 0px' });
    }

    targets.forEach((target, index) => {
      if (target.dataset.revealBound === 'true') return;
      target.dataset.revealBound = 'true';
      target.classList.add('animate-fade-up');
      target.style.transitionDelay = `${Math.min(index * 0.035, 0.28)}s`;
      revealObserver.observe(target);
    });
  };

  const observeDynamicContent = () => {
    if (!document.body) return;
    const observer = new MutationObserver(() => {
      bindCounterAnimations();
      bindProgressBarAnimations();
      bindRevealAnimations();
      bindAiLoading();
      initUiFeedback();
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['data-target']
    });
  };

  const cloneZeroedTrace = (trace) => {
    if (!trace || typeof trace !== 'object') return trace;
    const clone = { ...trace };
    const numericKeys = ['x', 'y', 'z', 'values', 'r', 'theta', 'base'];
    numericKeys.forEach((key) => {
      if (Array.isArray(clone[key])) {
        clone[key] = clone[key].map((value) => (typeof value === 'number' && Number.isFinite(value) ? 0 : value));
      } else if (key === 'base' && typeof clone[key] === 'number') {
        clone[key] = 0;
      }
    });
    if (clone.marker && typeof clone.marker.size === 'number') clone.marker.size = 0;
    if (clone.line && typeof clone.line.width === 'number') clone.line.width = 0;
    if (Array.isArray(clone.text)) {
      clone.text = clone.text.map((value) => animateTextValue(value, 0));
    }
    if (clone.type === 'pie' && Array.isArray(clone.values) && Array.isArray(clone.marker?.colors)) {
      const total = clone.values.reduce((sum, value) => sum + (Number(value) || 0), 0);
      clone.values = [...clone.values, total];
      if (Array.isArray(clone.labels)) clone.labels = [...clone.labels, ''];
      clone.marker = { ...clone.marker, colors: [...clone.marker.colors, 'rgba(0, 0, 0, 0)'] };
    }
    return clone;
  };

  const numericTraceKeys = ['x', 'y', 'z', 'values', 'r', 'theta', 'base'];

  const animateTextValue = (value, progress) => {
    if (typeof value === 'number' && Number.isFinite(value)) return value * progress;
    if (typeof value !== 'string' || progress >= 1) return value;
    const match = value.match(/^(\s*[^\d]*?)([-+]?\d+(?:\.\d+)?)(\s*%?\s*)$/);
    if (!match) return value;
    const precision = (match[2].split('.')[1] || '').length;
    const scale = 10 ** precision;
    const currentValue = Math.trunc(Number(match[2]) * progress * scale) / scale;
    return `${match[1]}${currentValue.toFixed(precision)}${match[3]}`;
  };

  const createAnimationFrames = (finalData, chartId) => {
    const frameCount = 100;
    const traces = finalData.map((_, index) => index);
    return Array.from({ length: frameCount }, (_, frameIndex) => {
      const progress = (frameIndex + 1) / frameCount;
      const data = finalData.map((trace) => {
        const frameTrace = {};
        const progressiveLine = trace.type === 'scatter'
          && String(trace.mode || '').includes('lines')
          && Array.isArray(trace.x)
          && Array.isArray(trace.y);
        const visiblePointCount = progressiveLine ? Math.ceil(progress * trace.y.length) : 0;
        numericTraceKeys.forEach((key) => {
          const value = trace[key];
          if (progressiveLine && key === 'x') {
            frameTrace.x = value;
            return;
          }
          if (progressiveLine && key === 'y') {
            frameTrace.y = value.map((item, index) => index < visiblePointCount ? item : null);
            return;
          }
          if (Array.isArray(value)) {
            frameTrace[key] = value.map((item) => (
              typeof item === 'number' && Number.isFinite(item) ? item * progress : item
            ));
          } else if (key === 'base' && typeof value === 'number') {
            frameTrace[key] = value * progress;
          }
        });
        if (Array.isArray(trace.text)) {
          frameTrace.text = trace.text.map((value) => animateTextValue(value, progress));
        }
        if (trace.marker && typeof trace.marker.size === 'number') {
          frameTrace.marker = { size: trace.marker.size * progress };
        }
        if (trace.line && typeof trace.line.width === 'number') {
          frameTrace.line = { width: trace.line.width * progress };
        }
        if (trace.type === 'pie' && Array.isArray(trace.values) && Array.isArray(trace.marker?.colors)) {
          const total = trace.values.reduce((sum, value) => sum + (Number(value) || 0), 0);
          frameTrace.values = progress < 1
            ? [...trace.values.map((value) => value * progress), total * (1 - progress)]
            : trace.values;
          if (Array.isArray(trace.labels)) {
            frameTrace.labels = progress < 1 ? [...trace.labels, ''] : trace.labels;
          }
          frameTrace.marker = {
            ...frameTrace.marker,
            colors: progress < 1 ? [...trace.marker.colors, 'rgba(0, 0, 0, 0)'] : trace.marker.colors
          };
        }
        return frameTrace;
      });
      return { name: `${chartId}-${frameIndex}`, data, traces };
    });
  };

  let chartAnimationId = 0;

  const animatePlotlyChart = async (chartTarget, finalData) => {
    if (!window.Plotly.addFrames) {
      await window.Plotly.animate(chartTarget, {
        data: finalData,
        traces: finalData.map((_, index) => index)
      }, {
        transition: { duration: 1500, easing: 'cubic-in-out' },
        frame: { duration: 1500, redraw: false }
      });
      return;
    }

    const chartId = `campusmind-${chartAnimationId++}`;
    const frames = createAnimationFrames(finalData, chartId);
    const frameNames = frames.map((frame) => frame.name);
    await window.Plotly.addFrames(chartTarget, frames);
    await window.Plotly.animate(chartTarget, frameNames, {
      mode: 'immediate',
      transition: { duration: 0, easing: 'linear' },
      frame: { duration: 16, redraw: finalData.some((trace) => trace.type === 'pie') }
    });
  };

  const chartAnimationEnabled = () => !reduceMotion;

  const chartPalette = {
    primary: '#4f46e5',
    ai: '#7c3aed',
    analytics: '#2563eb',
    success: '#10b981',
    warning: '#f59e0b',
    risk: '#ef4444',
    career: '#06b6d4',
    teal: '#0d9488'
  };

  const chartCategoryColors = (chartId, trace) => {
    const context = `${chartId} ${trace.name || ''}`.toLowerCase();
    if (/risk|critical|overdue|high priority/.test(context)) return chartPalette.risk;
    if (/career|readiness|skill/.test(context)) return chartPalette.career;
    if (/attendance|presence|completion|positive|success/.test(context)) return chartPalette.success;
    if (/warning|challeng|gap|pending|medium priority/.test(context)) return chartPalette.warning;
    if (/performance|academic|subject|trend|score/.test(context)) return chartPalette.analytics;
    if (/ai|insight|recommend/.test(context)) return chartPalette.ai;
    if (/learning|growth|progress/.test(context)) return chartPalette.teal;
    return chartPalette.primary;
  };

  const recolorChartData = (chartTarget, data) => data.map((trace) => {
    const recolored = { ...trace };
    const color = chartCategoryColors(chartTarget.id || '', trace);
    const coordinated = [chartPalette.analytics, chartPalette.primary, chartPalette.career, chartPalette.teal];

    if (trace.type === 'pie' && Array.isArray(trace.labels)) {
      const statusColors = { low: chartPalette.success, medium: chartPalette.warning, high: chartPalette.risk };
      recolored.marker = {
        ...(trace.marker || {}),
        colors: trace.labels.map((label, index) => statusColors[String(label).toLowerCase()] || coordinated[index % coordinated.length])
      };
    } else if (trace.marker && Array.isArray(trace.marker.color) && trace.marker.color.every((item) => typeof item === 'string')) {
      recolored.marker = {
        ...trace.marker,
        color: trace.marker.color.map((_, index) => coordinated[index % coordinated.length])
      };
    } else {
      recolored.marker = { ...(trace.marker || {}), color };
    }

    if (trace.line) recolored.line = { ...trace.line, color };
    return recolored;
  });

  const patchChartAnimations = () => {
    if (!window.Plotly || window.Plotly.__campusmindAnimationsPatched) return;

    const originalNewPlot = window.Plotly.newPlot.bind(window.Plotly);

    window.Plotly.newPlot = function (target, data, layout, config, ...rest) {
      const chartTarget = typeof target === 'string' ? document.getElementById(target) : target;
      const finalData = recolorChartData(chartTarget || {}, Array.isArray(data) ? data : [data]);
      const animationKey = JSON.stringify(finalData);
      const chartLayout = layout && typeof layout === 'object'
        ? {
          ...layout,
          font: { ...(layout.font || {}), family: 'Inter, system-ui, sans-serif', color: '#0f172a' },
          xaxis: layout.xaxis && layout.xaxis.showgrid !== false
            ? { ...layout.xaxis, gridcolor: '#e2e8f0' }
            : layout.xaxis,
          yaxis: layout.yaxis && layout.yaxis.showgrid !== false
            ? { ...layout.yaxis, gridcolor: '#e2e8f0' }
            : layout.yaxis
        }
        : layout;

      if (!chartTarget || !finalData.length) {
        return originalNewPlot(target, data, chartLayout, config, ...rest);
      }

      if (!chartAnimationEnabled()) {
        return originalNewPlot(target, data, chartLayout, config, ...rest);
      }

      if (chartTarget.dataset.plotlyAnimationKey === animationKey) {
        return originalNewPlot(target, data, chartLayout, config, ...rest);
      }

      chartTarget.dataset.plotlyAnimationKey = animationKey;
      chartTarget.dataset.plotlyAnimated = 'false';
      const initialData = finalData.map((trace) => cloneZeroedTrace(trace));
      const result = originalNewPlot(target, initialData, chartLayout, config, ...rest);
      const triggerAnimation = async () => {
        if (!chartTarget || chartTarget.dataset.plotlyAnimated === 'true') return;
        if (chartTarget.dataset.plotlyAnimationKey !== animationKey) return;
        chartTarget.dataset.plotlyAnimated = 'true';
        if (window.Plotly.animate) {
          await animatePlotlyChart(chartTarget, finalData);
        } else {
          originalNewPlot(target, data, chartLayout, config, ...rest);
        }
      };

      Promise.resolve(result).then(() => {
        const observer = new IntersectionObserver((entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              triggerAnimation();
              observer.unobserve(entry.target);
            }
          });
        }, { threshold: 0.18, rootMargin: '0px 0px -20px 0px' });

        observer.observe(chartTarget);
        chartTarget.classList.add('animate-chart');
        requestAnimationFrame(() => chartTarget.classList.add('is-visible'));
        setTimeout(() => {
          if (chartTarget.getBoundingClientRect().top < window.innerHeight + 200) {
            triggerAnimation();
          }
        }, 80);
      });
      return result;
    };

    window.Plotly.__campusmindAnimationsPatched = true;
  };

  const bindAiLoading = () => {
    const elements = document.querySelectorAll('[data-loading-label], [data-ai-action]');
    elements.forEach((button) => {
      if (button.dataset.aiLoadingBound === 'true') return;
      button.dataset.aiLoadingBound = 'true';
      button.addEventListener('click', () => {
        if (button.dataset.loadingLabel) {
          const originalText = button.textContent.trim();
          button.dataset.originalText = originalText;
          button.classList.add('is-loading');
          button.textContent = button.dataset.loadingLabel;
        }
      });
    });
  };

  const attachToastSystem = () => {
    if (document.querySelector('.toast-stack')) return;
    const stack = document.createElement('div');
    stack.className = 'toast-stack';
    document.body.appendChild(stack);

    const showToast = (message, type = 'success') => {
      if (!message) return;
      const toast = document.createElement('div');
      toast.className = `toast-item ${type}`;
      const content = document.createElement('div');
      content.textContent = message;
      toast.appendChild(content);
      stack.appendChild(toast);
      setTimeout(() => {
        toast.classList.add('is-closing');
        setTimeout(() => toast.remove(), 260);
      }, 2200);
    };

    window.CampusMindToasts = { show: showToast };
  };

  const initUiFeedback = () => {
    document.querySelectorAll('.alert').forEach((alert) => {
      alert.classList.add('animate-fade-up');
      alert.classList.add('is-visible');
    });

    document.querySelectorAll('[data-toast-message]').forEach((element) => {
      if (element.dataset.toastBound === 'true') return;
      element.dataset.toastBound = 'true';
      element.addEventListener('click', () => {
        if (window.CampusMindToasts) {
          window.CampusMindToasts.show(element.dataset.toastMessage, element.dataset.toastType || 'success');
        }
      });
    });
  };

  const init = () => {
    observeCounters();
    bindCounterAnimations();
    bindProgressBarAnimations();
    bindRevealAnimations();
    bindAiLoading();
    attachToastSystem();
    initUiFeedback();
    observeDynamicContent();
  };

  patchChartAnimations();

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init, { once: true });
  } else {
    init();
  }
})();
