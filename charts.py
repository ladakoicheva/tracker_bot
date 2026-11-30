import io
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from datetime import datetime, timedelta
from typing import List, Any


def build_period_chart(tasks: List[Any], start_date: str, end_date: str) -> io.BytesIO:
    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
    end_dt = datetime.strptime(end_date, "%Y-%m-%d")

    if start_dt > end_dt:
        raise ValueError("start_date must be <= end_date")

    date_list = []
    curr = start_dt
    while curr <= end_dt:
        date_list.append(curr.strftime("%Y-%m-%d"))
        curr += timedelta(days=1)

    hours_per_day = {d: 0.0 for d in date_list}

    for task in tasks:
        if not task["is_break"]:
            d = task["work_date"]
            if d in hours_per_day:
                hours_per_day[d] += task["duration_min"] / 60.0

    days_labels = [datetime.strptime(d, "%Y-%m-%d").strftime("%d.%m") for d in date_list]
    hours_values = [hours_per_day[d] for d in date_list]
    total_days = len(date_list)

    fig_width = 12 if total_days > 15 else 10
    label_fontsize = 7 if total_days > 15 else 8

    fig, ax = plt.subplots(figsize=(fig_width, 5), dpi=150)
    fig.patch.set_facecolor("#0F172A")
    ax.set_facecolor("#1E293B")

    bars = ax.bar(days_labels, hours_values, color="#38BDF8", width=0.6, edgecolor="#0284C7", linewidth=1)

    for bar in bars:
        height = bar.get_height()
        if height > 0:
            ax.annotate(
                f"{height:.1f}год",
                xy=(bar.get_x() + bar.get_width() / 2, height),
                xytext=(0, 3),
                textcoords="offset points",
                ha="center", va="bottom",
                color="#F8FAFC", fontsize=label_fontsize, fontweight="bold"
            )

    if total_days > 1:
        worked_days = [h for h in hours_values if h > 0]
        avg_hours = sum(worked_days) / len(worked_days) if worked_days else 0
        if avg_hours > 0:
            ax.axhline(
                avg_hours,
                color="#F43F5E",
                linestyle="--",
                linewidth=1.5,
                label=f"Середнє (роб. дні): {avg_hours:.1f}год/день"
            )
            ax.legend(facecolor="#1E293B", edgecolor="#334155", labelcolor="#F8FAFC", loc="upper right")

    ax.set_title(
        f"Аналітика роботи ({days_labels[0]} – {days_labels[-1]})",
        color="#F8FAFC", fontsize=12, pad=12, fontweight="bold"
    )
    ax.set_xlabel("Дата", color="#94A3B8", fontsize=10)
    ax.set_ylabel("Години", color="#94A3B8", fontsize=10)

    ax.set_ylim(bottom=0)
    ax.margins(y=0.15)
    ax.tick_params(colors="#94A3B8", labelsize=8)
    ax.grid(axis="y", color="#334155", linestyle=":", alpha=0.7)

    for spine in ax.spines.values():
        spine.set_color("#334155")

    if total_days > 10:
        ax.tick_params(axis="x", rotation=45)
        for label in ax.get_xticklabels():
            label.set_ha("right")

    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor(), edgecolor="none")
    buf.seek(0)
    plt.close(fig)
    return buf