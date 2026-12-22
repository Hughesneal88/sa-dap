/* Sensors.AFRICA dashboard frontend: filters, charts and downloads. */
(function () {
    'use strict';

    var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                  'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    /* Tip 12: all yearly bars are shades of one hue, light to dark. */
    var PALETTE = ['hsl(203 73% 72%)', 'hsl(203 70% 63%)', 'hsl(203 68% 54%)',
                   'hsl(203 65% 46%)', 'hsl(203 62% 39%)', 'hsl(203 60% 32%)',
                   'hsl(203 58% 26%)', 'hsl(203 56% 21%)', 'hsl(203 55% 17%)',
                   'hsl(203 54% 13%)'];
    var SERIES_A = '#d9534f';
    var SERIES_B = '#5b8dd9';
    var FONT_FAMILY = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif';

    var LABELS = {
        P0: 'PM10', P1: 'PM1', P2: 'PM2.5',
        temperature: 'Temperature', humidity: 'Humidity'
    };
    var UNITS = {P0: 'µg/m³', P1: 'µg/m³', P2: 'µg/m³', temperature: '°C', humidity: '%'};

    function byId(id) { return document.getElementById(id); }

    function metricMeta(data) {
        var label = LABELS[data.value_type] || data.value_type;
        var isAqi = data.units === 'aqi' && ['P0', 'P1', 'P2'].indexOf(data.value_type) !== -1;
        var unit = isAqi ? 'AQI' : (UNITS[data.value_type] || '');
        return {label: label, unit: unit, axis: unit ? label + ' (' + unit + ')' : label};
    }

    function hexAlpha(hex, alpha) {
        var r = parseInt(hex.slice(1, 3), 16);
        var g = parseInt(hex.slice(3, 5), 16);
        var b = parseInt(hex.slice(5, 7), 16);
        return 'rgba(' + r + ', ' + g + ', ' + b + ', ' + alpha + ')';
    }

    function dayOfMonth(timestamp) {
        if (!timestamp) { return null; }
        return Number(timestamp.slice(8, 10));
    }

    function hourOfDay(timestamp) {
        if (!timestamp) { return null; }
        return Number(timestamp.slice(11, 13));
    }

    function formatNumber(value, digits) {
        if (value === null || value === undefined || isNaN(value)) { return '–'; }
        return Number(value).toFixed(digits === undefined ? 1 : digits);
    }

    function formatDate(timestamp, withTime) {
        if (!timestamp) { return ''; }
        var text = timestamp.slice(0, 10);
        if (withTime && timestamp.length >= 16) { text += ' ' + timestamp.slice(11, 16) + ' UTC'; }
        return text;
    }

    /* ---------------------------------------------------------------- network */

    function getJSON(url) {
        return fetch(url, {headers: {Accept: 'application/json'}}).then(function (response) {
            return response.text().then(function (text) {
                var body = {};
                try { body = text ? JSON.parse(text) : {}; } catch (error) { body = {}; }
                if (!response.ok) {
                    var detail = body && body.detail ? body.detail : 'Request failed (' + response.status + ')';
                    if (typeof detail !== 'string') { detail = JSON.stringify(detail); }
                    throw new Error(detail);
                }
                return body;
            });
        });
    }

    function message(containerId, text, isError) {
        var node = byId(containerId);
        if (!node) { return; }
        if (window.Plotly && node.classList.contains('js-plotly-plot')) {
            try { window.Plotly.purge(node); } catch (error) { /* ignore */ }
        }
        node.innerHTML = '';
        var box = document.createElement('div');
        box.className = 'chart-message' + (isError ? ' is-error' : '');
        box.textContent = text;
        node.className = 'plot';
        node.appendChild(box);
    }

    /* Tip 19: an empty chart says what is empty, why, and offers the next step. */
    function emptyState(containerId, title, hint, actionLabel, action) {
        var node = byId(containerId);
        if (!node) { return; }
        if (window.Plotly && node.classList.contains('js-plotly-plot')) {
            try { window.Plotly.purge(node); } catch (error) { /* ignore */ }
        }
        node.className = 'plot';
        node.innerHTML = '';

        var box = document.createElement('div');
        box.className = 'empty-chart';

        var heading = document.createElement('p');
        heading.className = 'empty-chart-title';
        heading.textContent = title;

        var detail = document.createElement('p');
        detail.className = 'empty-chart-hint';
        detail.textContent = hint;

        box.appendChild(heading);
        box.appendChild(detail);

        if (actionLabel && action) {
            var button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-secondary btn-small';
            button.textContent = actionLabel;
            button.addEventListener('click', action);
            box.appendChild(button);
        }
        node.appendChild(box);
    }

    function focusStation() {
        var select = byId('city');
        if (select) { select.focus(); }
    }

    function plottingAvailable(containerId) {
        if (!window.Plotly) {
            message(containerId, 'Plotly did not load. Check your network connection and reload.', true);
            return false;
        }
        return true;
    }

    /* ----------------------------------------------------------------- layout */

    function layout(overrides) {
        var base = {
            margin: {t: 44, r: 18, b: 52, l: 62},
            paper_bgcolor: '#ffffff',
            plot_bgcolor: '#ffffff',
            font: {family: FONT_FAMILY, size: 12, color: '#4a5056'},
            hovermode: 'x unified',
            hoverlabel: {bgcolor: '#2f353b', bordercolor: '#2f353b',
                         font: {color: '#ffffff', size: 12}},
            legend: {orientation: 'h', x: 0, y: 1.14, xanchor: 'left',
                     font: {size: 12}, bgcolor: 'rgba(0,0,0,0)'},
            xaxis: {showgrid: false, zeroline: false, linecolor: '#dfe3e8',
                    ticks: 'outside', tickcolor: '#dfe3e8', automargin: true},
            yaxis: {showgrid: true, gridcolor: '#eef1f4', zeroline: false,
                    linecolor: '#dfe3e8', automargin: true}
        };
        return Object.assign(base, overrides || {});
    }

    var CHART_CONFIG = {
        responsive: true,
        displaylogo: false,
        modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d']
    };

    var drawnOnce = {};

    function draw(containerId, traces, chartLayout) {
        if (!plottingAvailable(containerId)) { return; }
        var node = byId(containerId);
        var redraw = drawnOnce[containerId];
        node.className = 'plot';
        node.innerHTML = '';
        node.removeAttribute('aria-busy');
        window.Plotly.react(node, traces, chartLayout, CHART_CONFIG);
        if (redraw) {
            node.classList.add('is-fading');
            void node.offsetWidth;
            node.classList.remove('is-fading');
        }
        drawnOnce[containerId] = true;
    }

    /* A calm skeleton the size of the result, shown while data loads. */
    function skeleton(containerId) {
        var node = byId(containerId);
        if (!node) { return; }
        if (window.Plotly && node.classList.contains('js-plotly-plot')) {
            try { window.Plotly.purge(node); } catch (error) { /* ignore */ }
        }
        node.className = 'plot';
        node.setAttribute('aria-busy', 'true');
        node.innerHTML = '';
        var box = document.createElement('div');
        box.className = 'skeleton';
        box.setAttribute('aria-hidden', 'true');
        [42, 68, 52, 84, 61, 76, 47, 88, 64, 73].forEach(function (height) {
            var bar = document.createElement('span');
            bar.className = 'skeleton-bar';
            bar.style.height = height + '%';
            box.appendChild(bar);
        });
        node.appendChild(box);
    }

    /* The press is answered at once; the skeleton waits 150 ms and stays 500 ms.
       Each load carries its own state so a slow earlier load cannot cancel a
       newer one. */
    function makeLoader(containerIds) {
        var token = 0;
        var first = true;

        function show(state) {
            if (state.token !== token) { return; }
            state.shownAt = Date.now();
            containerIds.forEach(skeleton);
        }

        return {
            start: function () {
                token += 1;
                var state = {token: token, timer: 0, shownAt: 0};
                if (first) {
                    first = false;
                    show(state);
                } else {
                    state.timer = setTimeout(function () { show(state); }, 150);
                }
                return state;
            },
            finish: function (state, callback) {
                clearTimeout(state.timer);
                if (state.token !== token) { return; }
                var wait = state.shownAt ? Math.max(0, 500 - (Date.now() - state.shownAt)) : 0;
                setTimeout(function () {
                    if (state.token === token) { callback(); }
                }, wait);
            }
        };
    }

    function rangeTraces(points, name, color, xValue) {
        var usable = points.filter(function (point) { return point.start; });
        var xs = usable.map(function (point) { return xValue(point.start); });
        return [
            {
                x: xs, y: usable.map(function (p) { return p.minimum; }),
                type: 'scatter', mode: 'lines', name: name + ' min',
                line: {color: color, width: 1}, showlegend: false, connectgaps: false,
                hovertemplate: 'Min %{y:.1f}<extra></extra>'
            },
            {
                x: xs, y: usable.map(function (p) { return p.maximum; }),
                type: 'scatter', mode: 'lines', name: name + ' max',
                line: {color: color, width: 1}, fill: 'tonexty',
                fillcolor: hexAlpha(color, 0.22), showlegend: false, connectgaps: false,
                hovertemplate: 'Max %{y:.1f}<extra></extra>'
            },
            {
                x: xs, y: usable.map(function (p) { return p.average; }),
                type: 'scatter', mode: 'lines', name: name,
                line: {color: color, width: 2.4}, connectgaps: true,
                hovertemplate: 'Average %{y:.1f}<extra>' + name + '</extra>'
            }
        ];
    }

    /* Median of the values in each 0.5 °C bin, for a readable trend line. */
    function binnedTrend(points, binSize, minCount) {
        var bins = {};
        points.forEach(function (point) {
            var key = (Math.round(point.x / binSize) * binSize).toFixed(1);
            if (!bins[key]) { bins[key] = []; }
            bins[key].push(point.y);
        });
        var floor = minCount || 1;
        return Object.keys(bins).sort(function (a, b) { return Number(a) - Number(b); })
            .filter(function (key) { return bins[key].length >= floor; })
            .map(function (key) {
                var values = bins[key].sort(function (a, b) { return a - b; });
                return {x: Number(key), y: values[Math.floor(values.length / 2)]};
            });
    }

    /* --------------------------------------------------------------- download */

    function toCSV(rows) {
        if (!rows.length) { return ''; }
        var headers = Object.keys(rows[0]);
        var lines = [headers.join(',')];
        rows.forEach(function (row) {
            lines.push(headers.map(function (header) {
                var value = row[header];
                if (value === null || value === undefined) { return ''; }
                var text = String(value);
                return /[",\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
            }).join(','));
        });
        return lines.join('\n');
    }

    function saveFile(filename, text, mime) {
        var blob = new Blob([text], {type: mime});
        var url = URL.createObjectURL(blob);
        var link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
    }

    function downloadBlock(rows, name, format) {
        if (!rows || !rows.length) {
            window.alert('There is no data to download yet. Press Update first.');
            return;
        }
        if (format === 'json') {
            saveFile(name + '.json', JSON.stringify(rows, null, 2), 'application/json');
        } else {
            saveFile(name + '.csv', toCSV(rows), 'text/csv;charset=utf-8');
        }
    }

    function wireDownloadButtons(getRows, getName) {
        var buttons = document.querySelectorAll('[data-download]');
        Array.prototype.forEach.call(buttons, function (button) {
            button.addEventListener('click', function () {
                downloadBlock(getRows(), getName(), button.getAttribute('data-download'));
            });
        });
    }

    function pointsRows(prefix, points) {
        return points.filter(function (point) { return point.start; }).map(function (point) {
            var row = {};
            row[prefix.label] = prefix.value;
            row.timestamp = point.start;
            row.average = point.average;
            row.minimum = point.minimum;
            row.maximum = point.maximum;
            return row;
        });
    }

    /* ----------------------------------------------------------------- yearly */

    function initYearly() {
        var form = byId('filters');
        var button = form.querySelector('button[type="submit"]');
        var current = null;
        var loader = makeLoader(['chart-months', 'chart-scatter']);

        function rows() {
            if (!current) { return []; }
            var out = [];
            current.years.forEach(function (series) {
                series.months.forEach(function (month) {
                    if (month.average === null) { return; }
                    out.push({
                        year: series.year,
                        month: month.month,
                        average: month.average,
                        minimum: month.minimum,
                        maximum: month.maximum
                    });
                });
            });
            return out;
        }

        function drawStats(stats) {
            byId('stat-max').textContent = formatNumber(stats.maximum);
            byId('stat-max-date').textContent = stats.max_at ? 'on ' + formatDate(stats.max_at) : '';
            byId('stat-min').textContent = formatNumber(stats.minimum);
            byId('stat-min-date').textContent = stats.min_at ? 'on ' + formatDate(stats.min_at) : '';
            byId('stat-avg').textContent = formatNumber(stats.average);
        }

        function drawMonths(data) {
            var meta = metricMeta(data);
            byId('title-months').textContent = 'Average monthly ' + meta.label + ' by year';
            var traces = data.years.map(function (series, index) {
                return {
                    type: 'bar',
                    name: String(series.year),
                    x: MONTHS,
                    y: series.months.map(function (month) { return month.average; }),
                    marker: {color: PALETTE[index % PALETTE.length]},
                    hovertemplate: '<b>%{y:.1f}</b> ' + meta.unit + '<extra>' + series.year + '</extra>'
                };
            }).filter(function (trace) {
                return trace.y.some(function (value) { return value !== null; });
            });

            if (!traces.length) {
                emptyState('chart-months', 'No monthly data for this selection',
                           'This city has no recorded readings for the years you picked. ' +
                           'Widen the years or pick another station.',
                           'Change station', focusStation);
                return;
            }
            var chartLayout = layout({barmode: 'group'});
            chartLayout.xaxis.type = 'category';
            chartLayout.xaxis.title = {text: 'Month'};
            chartLayout.yaxis.title = {text: meta.axis};
            draw('chart-months', traces, chartLayout);
        }

        function drawScatter(data) {
            var meta = metricMeta(data);
            byId('title-scatter').textContent = meta.label + ' and temperature comparison';
            var series = data.scatter.filter(function (item) { return item.points.length > 1; });
            var traces = [];
            series.forEach(function (item, index) {
                var color = PALETTE[index % PALETTE.length];
                traces.push({
                    type: 'scatter',
                    mode: 'markers',
                    x: item.points.map(function (point) { return point.x; }),
                    y: item.points.map(function (point) { return point.y; }),
                    text: item.points.map(function (point) { return point.date; }),
                    marker: {size: 4, opacity: 0.4, color: color},
                    showlegend: false,
                    hoverinfo: 'text',
                    hovertemplate: '%{text}<br>Min temp %{x:.1f} °C<br><b>%{y:.1f}</b>' +
                                   '<extra>' + item.year + '</extra>'
                });
                var trend = binnedTrend(item.points, 1, 5);
                traces.push({
                    type: 'scatter',
                    mode: 'lines',
                    name: String(item.year),
                    x: trend.map(function (point) { return point.x; }),
                    y: trend.map(function (point) { return point.y; }),
                    line: {color: color, width: 2.5},
                    hovertemplate: 'Median %{y:.0f} at %{x:.1f} °C<extra>' +
                                   item.year + '</extra>'
                });
            });

            if (!traces.length) {
                emptyState('chart-scatter', 'No days with both a value and a temperature',
                           'This city has no days in these years with a reading and a temperature. ' +
                           'Try another station or other years.',
                           'Change station', focusStation);
                return;
            }
            var chartLayout = layout({hovermode: 'closest'});
            chartLayout.xaxis.title = {text: 'Minimum daily temperature (°C)'};
            chartLayout.yaxis.title = {text: meta.axis};
            draw('chart-scatter', traces, chartLayout);
        }

        function load() {
            var params = new URLSearchParams({
                city: byId('city').value,
                value_type: byId('value_type').value,
                units: byId('units').value,
                from_year: byId('from_year').value,
                to_year: byId('to_year').value
            });
            var requestId = loader.start();
            button.disabled = true;
            button.textContent = 'Loading…';

            getJSON('/api/yearly?' + params.toString()).then(function (data) {
                loader.finish(requestId, function () {
                    current = data;
                    drawMonths(data);
                    drawScatter(data);
                    drawStats(data.stats);
                });
            }).catch(function (error) {
                loader.finish(requestId, function () {
                    console.error(error);
                    current = null;
                    emptyState('chart-months', 'Could not load data', error.message, 'Try again', load);
                    emptyState('chart-scatter', 'Could not load data', error.message, 'Try again', load);
                    byId('stat-max').textContent = '–';
                    byId('stat-min').textContent = '–';
                    byId('stat-avg').textContent = '–';
                });
            }).then(function () {
                button.disabled = false;
                button.textContent = 'Update charts';
            });
        }

        form.addEventListener('submit', function (event) {
            event.preventDefault();
            load();
        });
        wireDownloadButtons(rows, function () {
            return 'sensors_africa_yearly_' + byId('city').value;
        });
        if (byId('city').value) { load(); }
    }

    /* ---------------------------------------------------------------- monthly */

    function initMonthly() {
        var form = byId('filters');
        var button = form.querySelector('button[type="submit"]');
        var current = null;
        var loader = makeLoader(['chart-value', 'chart-temperature']);

        function rows() {
            if (!current) { return []; }
            var out = [];
            current.periods.forEach(function (period) {
                pointsRows({label: 'period', value: period.label}, period.value)
                    .forEach(function (row) { out.push(row); });
            });
            return out;
        }

        function drawPeriod(data, containerId, titleId, field) {
            var meta = metricMeta(data);
            byId(titleId).textContent = field === 'value'
                ? 'Daily min-max ' + meta.label + ' comparison'
                : 'Daily min-max temperature comparison';
            var traces = [];
            var hasPoints = false;
            data.periods.forEach(function (period, index) {
                var points = period[field] || [];
                if (field === 'value' && !points.length) { return; }
                if (points.length) { hasPoints = true; }
                var color = index === 0 ? SERIES_A : SERIES_B;
                traces = traces.concat(rangeTraces(points, period.label, color, dayOfMonth));
            });

            if (!hasPoints) {
                emptyState(containerId, 'No data for these months',
                           'This city has no recorded readings for the selected months. ' +
                           'Try another month or station.',
                           'Change months', function () { byId('month_a').focus(); });
                return;
            }
            var chartLayout = layout({});
            chartLayout.xaxis.title = {text: 'Day'};
            chartLayout.xaxis.dtick = 5;
            chartLayout.xaxis.range = [0.5, 31.5];
            chartLayout.yaxis.title = {text: field === 'value' ? meta.axis : 'Temperature (°C)'};
            draw(containerId, traces, chartLayout);
        }

        function load() {
            var params = new URLSearchParams({
                city: byId('city').value,
                value_type: byId('value_type').value,
                units: byId('units').value,
                month_a: byId('month_a').value
            });
            if (byId('month_b').value) { params.set('month_b', byId('month_b').value); }

            var requestId = loader.start();
            button.disabled = true;
            button.textContent = 'Loading…';

            getJSON('/api/monthly?' + params.toString()).then(function (data) {
                loader.finish(requestId, function () {
                    current = data;
                    drawPeriod(data, 'chart-value', 'title-value', 'value');
                    drawPeriod(data, 'chart-temperature', 'title-temperature', 'temperature');
                });
            }).catch(function (error) {
                loader.finish(requestId, function () {
                    console.error(error);
                    current = null;
                    emptyState('chart-value', 'Could not load data', error.message, 'Try again', load);
                    emptyState('chart-temperature', 'Could not load data', error.message, 'Try again', load);
                });
            }).then(function () {
                button.disabled = false;
                button.textContent = 'Update charts';
            });
        }

        form.addEventListener('submit', function (event) {
            event.preventDefault();
            load();
        });
        wireDownloadButtons(rows, function () {
            return 'sensors_africa_monthly_' + byId('city').value;
        });
        if (byId('city').value) { load(); }
    }

    /* ------------------------------------------------------------------ daily */

    function initDaily() {
        var form = byId('filters');
        var button = form.querySelector('button[type="submit"]');
        var current = null;
        var loader = makeLoader(['chart-value', 'chart-temperature']);

        function rows() {
            if (!current) { return []; }
            return pointsRows({label: 'hour', value: null}, current.value)
                .map(function (row) {
                    row.hour = hourOfDay(row.timestamp);
                    return row;
                });
        }

        function drawHours(data, containerId, titleId, titleText, points, yTitle) {
            if (titleId) { byId(titleId).textContent = titleText; }
            if (!points || !points.length) {
                emptyState(containerId, 'No data for this day',
                           'This city has no recorded readings on the selected day. ' +
                           'Try another day or station.',
                           'Change day', function () { byId('date').focus(); });
                return;
            }
            var chartLayout = layout({});
            chartLayout.xaxis.title = {text: 'Hour (UTC)'};
            chartLayout.xaxis.dtick = 3;
            chartLayout.xaxis.range = [-0.5, 23.5];
            chartLayout.yaxis.title = {text: yTitle};
            draw(containerId, rangeTraces(points, titleText, SERIES_A, hourOfDay), chartLayout);
        }

        function drawStats(stats) {
            byId('stat-max').textContent = formatNumber(stats.maximum);
            byId('stat-max-date').textContent = stats.max_at ? 'at ' + formatDate(stats.max_at, true) : '';
            byId('stat-min').textContent = formatNumber(stats.minimum);
            byId('stat-min-date').textContent = stats.min_at ? 'at ' + formatDate(stats.min_at, true) : '';
            byId('stat-avg').textContent = formatNumber(stats.average);
        }

        function load() {
            var params = new URLSearchParams({
                city: byId('city').value,
                value_type: byId('value_type').value,
                units: byId('units').value,
                date: byId('date').value
            });
            var requestId = loader.start();
            button.disabled = true;
            button.textContent = 'Loading…';

            getJSON('/api/daily?' + params.toString()).then(function (data) {
                loader.finish(requestId, function () {
                    current = data;
                    var meta = metricMeta(data);
                    drawHours(data, 'chart-value', 'title-value',
                              'Hourly ' + meta.label, data.value, meta.axis);
                    drawHours(data, 'chart-temperature', 'title-temperature',
                              'Hourly temperature', data.temperature, 'Temperature (°C)');
                    drawStats(data.stats);
                });
            }).catch(function (error) {
                loader.finish(requestId, function () {
                    console.error(error);
                    current = null;
                    emptyState('chart-value', 'Could not load data', error.message, 'Try again', load);
                    emptyState('chart-temperature', 'Could not load data', error.message, 'Try again', load);
                    byId('stat-max').textContent = '–';
                    byId('stat-min').textContent = '–';
                    byId('stat-avg').textContent = '–';
                });
            }).then(function () {
                button.disabled = false;
                button.textContent = 'Update charts';
            });
        }

        /* Raw station downloads */
        function loadStations() {
            var select = byId('station');
            if (!select) { return; }
            var city = byId('city').value;
            select.innerHTML = '<option value="">Loading stations…</option>';
            getJSON('/api/stations?city=' + encodeURIComponent(city)).then(function (data) {
                select.innerHTML = '';
                if (!data.stations.length) {
                    select.innerHTML = '<option value="">No stations found</option>';
                    return;
                }
                data.stations.forEach(function (station) {
                    var option = document.createElement('option');
                    option.value = String(station.sensor_ids[0]);
                    option.textContent = station.name;
                    option.title = 'Sensor ' + station.sensor_ids[0];
                    select.appendChild(option);
                });
            }).catch(function () {
                select.innerHTML = '<option value="">Stations unavailable</option>';
            });
        }

        function rawUrl(format) {
            var sensorId = byId('station').value;
            var day = byId('date').value;
            if (!sensorId || !day) {
                window.alert('Choose a station and a day first.');
                return null;
            }
            var start = new Date(day + 'T00:00:00Z');
            var end = new Date(start.getTime() + 24 * 60 * 60 * 1000);
            var params = new URLSearchParams({
                sensor_id: sensorId,
                start: start.toISOString(),
                end: end.toISOString(),
                format: format
            });
            return '/api/download/readings?' + params.toString();
        }

        form.addEventListener('submit', function (event) {
            event.preventDefault();
            load();
            loadStations();
        });
        byId('city').addEventListener('change', loadStations);

        Array.prototype.forEach.call(document.querySelectorAll('#raw-csv, #raw-json'), function (link) {
            link.addEventListener('click', function () {
                var format = link.id === 'raw-json' ? 'json' : 'csv';
                var url = rawUrl(format);
                if (url) { window.location.href = url; }
            });
        });

        wireDownloadButtons(rows, function () {
            return 'sensors_africa_daily_' + byId('city').value + '_' + byId('date').value;
        });
        loadStations();
        if (byId('city').value) { load(); }
    }

    /* ------------------------------------------------------------------- boot */

    document.addEventListener('DOMContentLoaded', function () {
        var page = document.body.getAttribute('data-page');
        if (page === 'yearly') { initYearly(); }
        if (page === 'monthly') { initMonthly(); }
        if (page === 'daily') { initDaily(); }
    });
})();
