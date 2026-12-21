(function ($) {
    'use strict';

    const dashboardText = document.getElementById('dashboard').dataset;
    const endpoint = dashboardText.manageUrl;
    const gateway = document.getElementById('binding_status');
    const gatewayStatus = document.getElementById('binding_status_text');
    const gatewayDetail = document.getElementById('gateway-detail');
    const refresh = document.getElementById('gateway-refresh');

    function setGatewayState(state, label, detail = '') {
        gateway.dataset.state = state;
        gateway.classList.toggle('is-up', state === 'up');
        gateway.classList.toggle('is-down', state === 'down');
        gatewayStatus.textContent = label;
        gatewayDetail.textContent = detail;
        gatewayDetail.hidden = !detail;
    }

    function checkGateway() {
        refresh.disabled = true;
        setGatewayState('checking', dashboardText.checking);
        $.ajax({ url: endpoint, data: {s: 'gw_state'}, dataType: 'json' })
            .done(data => {
                if (data.status) setGatewayState('up', dashboardText.reachable);
                else setGatewayState('down', dashboardText.unreachable, data.message);
            })
            .fail(xhr => {
                setGatewayState('down', dashboardText.checkFailed, ajaxErrorMessage(xhr));
                if (xhr.status === 401) showAjaxError(xhr);
            })
            .always(() => { refresh.disabled = false; });
    }

    refresh.addEventListener('click', checkGateway);
    checkGateway();

    const stats = JSON.parse(document.getElementById('submission-counts').textContent);
    if (stats.total) {
        const ring = document.getElementById('status-ring');
        ring.style.setProperty('--success-end', `${stats.success / stats.total * 100}%`);
        ring.style.setProperty('--failed-end', `${(stats.success + stats.failed) / stats.total * 100}%`);
        ring.classList.add('has-counts');
    }

    const chart = document.getElementById('timeline-chart');
    const plot = document.getElementById('timeline-plot');
    const canvas = document.getElementById('timeline-canvas');
    const ticks = document.getElementById('timeline-ticks');
    const dates = document.getElementById('timeline-dates');
    const empty = document.getElementById('timeline-empty');
    const details = document.getElementById('timeline-data');
    const table = details.querySelector('tbody');
    const error = document.getElementById('timeline-error');
    const buttons = [...document.querySelectorAll('[data-grouping]')];
    const range = document.getElementById('timeline-range');
    const locale = document.documentElement.lang;
    const count = new Intl.NumberFormat(locale);
    const series = ['success', 'failed', 'unknown'];
    const chartDate = new Intl.DateTimeFormat(locale, {month: 'short', day: 'numeric', timeZone: 'UTC'});
    const chartMonth = new Intl.DateTimeFormat(locale, {month: 'short', year: 'numeric', timeZone: 'UTC'});

    function axisDate(label, grouping) {
        if (grouping === 'daily') return chartDate.format(new Date(label));
        if (grouping === 'monthly') return chartMonth.format(new Date(`${label}-01`));
        return label;
    }

    function addText(parent, tag, value) {
        const element = document.createElement(tag);
        element.textContent = value;
        parent.append(element);
        return element;
    }

    let graph;
    function drawTimeline() {
        if (!graph) return;
        const {data, maximum} = graph;
        const {width, height} = canvas.getBoundingClientRect();
        if (!width || !height) return;
        const ratio = window.devicePixelRatio || 1;
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);

        const context = canvas.getContext('2d');
        context.scale(ratio, ratio);
        const colors = getComputedStyle(document.documentElement);
        const variable = {success: '--chart-success', failed: '--chart-danger', unknown: '--chart-neutral'};
        series.forEach(name => {
            if (!data[name].some(Boolean)) return;
            const points = data[name].map((value, index) => [
                (index + .5) * width / data.labels.length,
                height - value / maximum * (height - 4) - 2,
            ]);
            context.strokeStyle = colors.getPropertyValue(variable[name]).trim();
            context.fillStyle = context.strokeStyle;
            context.lineWidth = 2;
            context.beginPath();
            context.moveTo(...points[0]);
            points.slice(1).forEach(point => context.lineTo(...point));
            context.stroke();
            points.forEach(([x, y]) => {
                context.beginPath();
                context.arc(x, y, 2, 0, 2 * Math.PI);
                context.fill();
            });
        });
    }

    new ResizeObserver(drawTimeline).observe(canvas);
    $(document).on('themechange', drawTimeline);

    function renderTimeline(data, grouping) {
        const peak = Math.max(0, ...series.flatMap(name => data[name]));
        const magnitude = 10 ** Math.floor(Math.log10(Math.max(1, peak / 4)));
        const step = peak ? Math.ceil(peak / (4 * magnitude)) * magnitude : 1;

        plot.replaceChildren();
        ticks.replaceChildren();
        dates.replaceChildren();
        table.replaceChildren();
        empty.hidden = peak > 0;
        details.hidden = peak === 0;
        chart.classList.toggle('is-empty', peak === 0);

        for (let level = 4; level >= 0; level--) addText(ticks, 'span', peak ? count.format(level * step) : '');

        data.labels.forEach((label, index) => {
            const column = document.createElement('div');
            column.className = 'chart-column';
            const values = series.map(name => count.format(data[name][index]));
            column.title = [label, ...series.map((name, i) => `${dashboardText[name]}: ${values[i]}`)].join('\n');
            plot.append(column);

            if (peak) {
                const row = document.createElement('tr');
                addText(row, 'th', label).scope = 'row';
                values.forEach(value => addText(row, 'td', value));
                table.append(row);
            }
        });

        const labelIndexes = [0, Math.floor((data.labels.length - 1) / 2), data.labels.length - 1];
        labelIndexes.forEach(index => addText(dates, 'span', axisDate(data.labels[index], grouping)));
        graph = {data, maximum: 4 * step};
        drawTimeline();
    }

    renderTimeline(JSON.parse(document.getElementById('initial-timeline').textContent), 'daily');

    buttons.forEach(button => button.addEventListener('click', () => {
        if (chart.dataset.loading) return;
        const grouping = button.dataset.grouping;
        const active = buttons.find(item => item.classList.contains('active'));
        if (active === button && error.hidden) return;

        error.hidden = true;
        chart.setAttribute('aria-busy', 'true');
        buttons.forEach(item => item.setAttribute('aria-disabled', 'true'));
        $.ajax({
            url: endpoint,
            data: {s: 'submit_log_timeline', grouping},
            dataType: 'json',
            beforeSend: () => { chart.dataset.loading = 'true'; }
        }).done(data => {
            renderTimeline(data, grouping);
            active.classList.remove('active');
            active.setAttribute('aria-pressed', 'false');
            button.classList.add('active');
            button.setAttribute('aria-pressed', 'true');
            range.textContent = button.dataset.range;
        }).fail(xhr => {
            error.hidden = false;
            if (xhr.status === 401) showAjaxError(xhr);
        }).always(() => {
            chart.removeAttribute('data-loading');
            chart.setAttribute('aria-busy', 'false');
            buttons.forEach(item => item.removeAttribute('aria-disabled'));
        });
    }));
})(jQuery);
