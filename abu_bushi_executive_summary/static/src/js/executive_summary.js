/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const pad = (n) => String(n).padStart(2, "0");
const fmtDate = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

const PRESETS = [
    { key: "today", label: "اليوم" },
    { key: "week", label: "الأسبوع" },
    { key: "month", label: "الشهر" },
    { key: "quarter", label: "الربع" },
    { key: "year", label: "السنة" },
    { key: "custom", label: "مخصص" },
];

function presetRange(key) {
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    let from = today;
    if (key === "week") {
        // الأسبوع يبدأ من السبت
        const back = (today.getDay() + 1) % 7;
        from = new Date(today.getFullYear(), today.getMonth(), today.getDate() - back);
    } else if (key === "month") {
        from = new Date(today.getFullYear(), today.getMonth(), 1);
    } else if (key === "quarter") {
        from = new Date(today.getFullYear(), Math.floor(today.getMonth() / 3) * 3, 1);
    } else if (key === "year") {
        from = new Date(today.getFullYear(), 0, 1);
    }
    return { from: fmtDate(from), to: fmtDate(today) };
}

export class ExecutiveSummary extends Component {
    static template = "abu_bushi_executive_summary.Main";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.presets = PRESETS;
        const range = presetRange("month");
        this.state = useState({
            preset: "month",
            from: range.from,
            to: range.to,
            tab: "sales",
            loading: true,
            error: false,
            data: null,
        });
        onWillStart(() => this.load());
    }

    async load() {
        this.state.loading = true;
        this.state.error = false;
        try {
            this.state.data = await this.orm.call("abu.executive.summary", "get_data", [
                this.state.from,
                this.state.to,
            ]);
        } catch (e) {
            console.error(e);
            this.state.error = true;
        }
        this.state.loading = false;
    }

    setPreset(key) {
        this.state.preset = key;
        if (key !== "custom") {
            const r = presetRange(key);
            this.state.from = r.from;
            this.state.to = r.to;
            this.load();
        }
    }

    setCustom(which, value) {
        if (!value) {
            return;
        }
        this.state[which] = value;
        if (this.state.from && this.state.to) {
            this.load();
        }
    }

    setTab(key) {
        this.state.tab = key;
    }

    get section() {
        return this.state.data && this.state.data.sections.find((s) => s.key === this.state.tab);
    }

    fmt(value, type) {
        if (value === null || value === undefined || value === false) {
            return "—";
        }
        const opts = { maximumFractionDigits: 2 };
        if (type === "money") {
            return Number(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        }
        if (type === "days") {
            return Number(value).toLocaleString("en-US", { maximumFractionDigits: 0 }) + " يوم";
        }
        return Number(value).toLocaleString("en-US", opts);
    }

    delta(card) {
        if (card.prev === null || card.prev === undefined) {
            return null;
        }
        const cur = card.value || 0;
        const prev = card.prev || 0;
        let text;
        let sign = 0;
        if (prev === 0) {
            if (cur === 0) {
                text = "0%";
            } else {
                text = "جديد";
                sign = 1;
            }
        } else {
            const pct = ((cur - prev) / Math.abs(prev)) * 100;
            sign = pct > 0 ? 1 : pct < 0 ? -1 : 0;
            text = `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`;
        }
        let cls = "is-neutral";
        if (sign !== 0 && card.good) {
            const good = (card.good === "up" && sign > 0) || (card.good === "down" && sign < 0);
            cls = good ? "is-good" : "is-bad";
        }
        const icon = sign > 0 ? "fa-arrow-up" : sign < 0 ? "fa-arrow-down" : "fa-minus";
        return { text, cls, icon };
    }
}

registry.category("actions").add("abu_executive_summary", ExecutiveSummary);
