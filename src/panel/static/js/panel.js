/* 日省面板图表：只负责「取 /api JSON → 画图」，不含业务逻辑。
 * 新增图表 = 在页面加一个 data-chart/data-url 的 div + 在 builders 里加一个 option 构造器。 */
(function () {
  "use strict";

  var MIN = 60000;
  function minutes(ms) { return Math.round(((ms || 0) / MIN) * 10) / 10; }

  function getJSON(url) {
    return fetch(url, { headers: { Accept: "application/json" } }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  var BASE = { grid: { left: 56, right: 24, top: 32, bottom: 48 } };
  var ACCENT = "#0d9488";

  var builders = {
    "day-hours": function (d) {
      var f = d.facts || {};
      var data = (f.by_hour_attention_ms || f.by_hour_ms || []).map(minutes);
      return Object.assign({}, BASE, {
        tooltip: {
          trigger: "axis",
          formatter: function (p) { return p[0].name + " 点<br/>页面停留 " + p[0].value + " 分钟"; }
        },
        xAxis: { type: "category", data: data.map(function (_, i) { return i + " 点"; }) },
        yAxis: { type: "value", name: "分钟" },
        series: [{ type: "bar", data: data, itemStyle: { color: ACCENT } }]
      });
    },

    "top": function (d) {
      var items = d.groups.slice().reverse();
      return Object.assign({}, BASE, {
        grid: { left: 130, right: 24, top: 24, bottom: 40 },
        tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
        xAxis: { type: "value", name: "分钟" },
        yAxis: { type: "category", data: items.map(function (g) { return g.display_name; }) },
        series: [{
          type: "bar",
          data: items.map(function (g) { return minutes(g.attention_ms); }),
          itemStyle: { color: ACCENT }
        }]
      });
    },

    "weekday-hour": function (d) {
      var data = [];
      d.matrix.forEach(function (row, w) {
        row.forEach(function (v, h) { data.push([h, w, minutes(v)]); });
      });
      return {
        tooltip: {
          position: "top",
          formatter: function (p) {
            return d.weekdays[p.value[1]] + " " + p.value[0] + " 点<br/>" +
              (d.metric === "total" ? "记录时长 " : "页面停留 ") + p.value[2] + " 分钟";
          }
        },
        grid: { left: 56, right: 24, top: 24, bottom: 64 },
        xAxis: {
          type: "category",
          data: d.hours.map(function (h) { return h + " 点"; }),
          splitArea: { show: true }
        },
        yAxis: { type: "category", data: d.weekdays, splitArea: { show: true } },
        visualMap: {
          min: 0, max: Math.max(1, minutes(d.max_ms)), calculable: true,
          orient: "horizontal", left: "center", bottom: 0, text: ["多", "少"]
        },
        series: [{ type: "heatmap", data: data, label: { show: false } }]
      };
    },

    "calendar": function (d) {
      var data = d.days.map(function (r) { return [r.day, minutes(r.attention_ms)]; });
      var max = Math.max.apply(null, data.map(function (x) { return x[1]; }).concat([1]));
      return {
        tooltip: {
          position: "top",
          formatter: function (p) { return p.value[0] + "<br/>页面停留 " + p.value[1] + " 分钟"; }
        },
        visualMap: {
          min: 0, max: max, calculable: true,
          orient: "horizontal", left: "center", top: 0, text: ["多", "少"]
        },
        calendar: {
          top: 44, left: 32, right: 32, cellSize: ["auto", 18],
          range: [d.from, d.to],
          splitLine: { show: true, lineStyle: { color: "#e5e7eb" } },
          itemStyle: { borderWidth: 1, borderColor: "#f1f5f9" },
          dayLabel: { nameMap: "cn" },
          monthLabel: { nameMap: "cn" }
        },
        series: [{ type: "heatmap", coordinateSystem: "calendar", data: data }]
      };
    },

    "trend": function (d) {
      return Object.assign({}, BASE, {
        legend: { data: ["页面停留", "记录时长"] },
        tooltip: { trigger: "axis" },
        xAxis: { type: "category", data: d.days.map(function (r) { return r.day.slice(5); }) },
        yAxis: { type: "value", name: "分钟" },
        series: [
          {
            name: "页面停留", type: "line", smooth: true,
            data: d.days.map(function (r) { return minutes(r.attention_ms); })
          },
          {
            name: "记录时长", type: "line", smooth: true,
            data: d.days.map(function (r) { return minutes(r.total_ms); })
          }
        ]
      });
    },

    "coverage": function (d) {
      return Object.assign({}, BASE, {
        legend: { data: ["有记录时段", "无记录时段"] },
        tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
        xAxis: { type: "category", data: d.days.map(function (r) { return r.day.slice(5); }) },
        yAxis: { type: "value", name: "小时", max: 24 },
        series: [
          {
            name: "有记录时段", type: "bar", stack: "h",
            data: d.days.map(function (r) { return r.active_hours; }),
            itemStyle: { color: ACCENT }
          },
          {
            name: "无记录时段", type: "bar", stack: "h",
            data: d.days.map(function (r) { return r.blank_hours; }),
            itemStyle: { color: "#e2e8f0" }
          }
        ]
      });
    }
  };

  function render(node) {
    var kind = node.getAttribute("data-chart");
    var url = node.getAttribute("data-url");
    var build = builders[kind];
    if (!build || !url || !window.echarts) { return; }
    getJSON(url).then(function (data) {
      var chart = window.echarts.init(node);
      chart.setOption(build(data));
      window.addEventListener("resize", function () { chart.resize(); });
    }).catch(function (err) {
      node.innerHTML = '<p class="muted">图表加载失败：' + err.message + "</p>";
    });
  }

  document.querySelectorAll("[data-chart]").forEach(render);

  // ── 日报开关（面板唯一的写操作；写请求必须带 CSRF 头）──
  function csrfHeaders() {
    var meta = document.querySelector('meta[name="csrf-header"]');
    var name = meta ? meta.getAttribute("content") : "X-Sophrosyne-CSRF";
    var headers = { "Content-Type": "application/json" };
    headers[name] = "1";
    return headers;
  }

  function wireReport() {
    var sw = document.getElementById("report-switch");
    var btn = document.getElementById("report-refresh");
    var status = document.getElementById("report-status");
    if (!sw && !btn) { return; }

    function run(url) {
      if (status) { status.textContent = "生成中…（LLM 推理可能要十几秒）"; }
      fetch(url, { method: "POST", headers: csrfHeaders(), body: "{}" })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (res) {
          if (res.ok && res.d.ok) {
            if (status) {
              status.textContent = (res.d.action === "created" ? "已生成首版" : "已增量更新") +
                "（origin=" + res.d.origin + (res.d.degraded ? "，降级：" + res.d.degraded : "") + "）";
            }
            setTimeout(function () { location.reload(); }, 600);
          } else {
            if (sw) { sw.checked = false; }
            if (status) {
              status.textContent = "未生成：" + (res.d.reason || res.d.error || res.d.action || "未知错误");
            }
          }
        })
        .catch(function (err) {
          if (sw) { sw.checked = false; }
          if (status) { status.textContent = "请求失败：" + err.message; }
        });
    }

    if (sw) {
      sw.addEventListener("change", function () { if (sw.checked) { run(sw.dataset.url); } });
    }
    if (btn) {
      btn.addEventListener("click", function () { run(btn.dataset.url); });
    }
  }

  wireReport();
})();
