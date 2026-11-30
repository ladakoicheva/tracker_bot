import io
import html
import base64
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from weasyprint import HTML
from typing import List, Any


def fmt_duration(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} хв"
    hours = minutes // 60
    rem = minutes % 60
    if rem == 0:
        return f"{hours} год"
    return f"{hours} год {rem} хв"


def generate_task_barchart_base64(tasks: List[Any]) -> str:
    work_tasks = [t for t in tasks if not t["is_break"]]
    if not work_tasks:
        return ""

    title_durations = {}
    for t in work_tasks:
        title = t["title"]
        title_durations[title] = title_durations.get(title, 0) + t["duration_min"]

    sorted_tasks = sorted(title_durations.items(), key=lambda x: x[1])
    titles = [t[0] if len(t[0]) <= 25 else t[0][:22] + "..." for t in sorted_tasks]
    durations = [d / 60.0 for _, d in sorted_tasks]

    fig, ax = plt.subplots(figsize=(6, max(2.5, len(titles) * 0.4)), dpi=150)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#F8FAFC")

    ax.barh(titles, durations, color="#0EA5E9", height=0.5)
    ax.set_xlabel("Години", fontsize=9, color="#475569")
    ax.tick_params(colors="#475569", labelsize=8)
    ax.grid(axis="x", color="#E2E8F0", linestyle="--", alpha=0.7)

    for spine in ax.spines.values():
        spine.set_color("#CBD5E1")

    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=fig.get_facecolor(), edgecolor="none")
    buf.seek(0)
    plt.close(fig)

    encoded = base64.b64encode(buf.read()).decode("utf-8")
    return f"data:image/png;base64,{encoded}"


def build_daily_pdf(tasks: List[Any], work_date: str) -> bytes:
    total_work_min = sum(t["duration_min"] for t in tasks if not t["is_break"])
    total_break_min = sum(t["duration_min"] for t in tasks if t["is_break"])
    work_tasks = [t for t in tasks if not t["is_break"]]
    task_count = len(work_tasks)

    total_span_min = total_work_min + total_break_min
    focus_pct = round((total_work_min / total_span_min * 100) if total_span_min > 0 else 0)

    largest_task = max(work_tasks, key=lambda x: x["duration_min"]) if work_tasks else None
    chart_data_uri = generate_task_barchart_base64(tasks)

    rows_html = ""
    for idx, t in enumerate(tasks, 1):
        badge_cls = "badge-break" if t["is_break"] else "badge-work"
        badge_txt = "Перерва" if t["is_break"] else "Робота"
        share = round((t["duration_min"] / total_work_min * 100) if (not t["is_break"] and total_work_min > 0) else 0)
        share_str = f"{share}%" if not t["is_break"] else "—"

        rows_html += f"""
        <tr>
            <td>{idx}</td>
            <td>{html.escape(t['start_time'])} – {html.escape(t['end_time'])}</td>
            <td>{html.escape(t['title'])}</td>
            <td><span class="badge {badge_cls}">{badge_txt}</span></td>
            <td>{fmt_duration(t['duration_min'])}</td>
            <td>{share_str}</td>
        </tr>
        """

    total_share_str = "100%" if total_work_min > 0 else "0%"

    html_content = f"""
    <!DOCTYPE html>
    <html lang="uk">
    <head>
        <meta charset="UTF-8">
        <style>
            @page {{
                size: A4;
                margin: 20mm;
                @bottom-right {{
                    content: "Стор. " counter(page) " з " counter(pages);
                    font-size: 9pt;
                    color: #64748B;
                }}
            }}
            body {{
                font-family: 'Helvetica Neue', Helvetica, Arial, sans-serif;
                color: #1E293B;
                font-size: 10pt;
                line-height: 1.4;
                margin: 0;
            }}
            h1 {{
                font-size: 20pt;
                color: #0F172A;
                margin-bottom: 5px;
            }}
            .subtitle {{
                font-size: 11pt;
                color: #64748B;
                margin-bottom: 20px;
            }}
            .kpi-container {{
                display: flex;
                justify-content: space-between;
                gap: 12px;
                margin-bottom: 20px;
            }}
            .kpi-card {{
                flex: 1;
                background: #F1F5F9;
                border-radius: 8px;
                padding: 12px;
                box-sizing: border-box;
                text-align: center;
            }}
            .kpi-value {{
                font-size: 14pt;
                font-weight: bold;
                color: #0284C7;
                margin-top: 4px;
            }}
            .kpi-label {{
                font-size: 8pt;
                color: #64748B;
                text-transform: uppercase;
            }}
            .highlight-box {{
                background: #EFF6FF;
                border-left: 4px solid #3B82F6;
                padding: 12px;
                border-radius: 4px;
                margin-bottom: 20px;
            }}
            .highlight-title {{
                font-weight: bold;
                color: #1E40AF;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                margin-top: 10px;
                margin-bottom: 20px;
            }}
            th, td {{
                border: 1px solid #E2E8F0;
                padding: 8px 10px;
                text-align: left;
            }}
            th {{
                background: #F8FAFC;
                color: #475569;
                font-weight: bold;
            }}
            tfoot td {{
                background: #F8FAFC;
                font-weight: bold;
                color: #0F172A;
            }}
            .badge {{
                padding: 2px 6px;
                border-radius: 4px;
                font-size: 8pt;
                font-weight: bold;
            }}
            .badge-work {{
                background: #E0F2FE;
                color: #0369A1;
            }}
            .badge-break {{
                background: #FEF3C7;
                color: #92400E;
            }}
            .chart-container {{
                text-align: center;
                margin: 20px 0;
            }}
            .chart-container img {{
                max-width: 100%;
                height: auto;
            }}
        </style>
    </head>
    <body>
        <h1>Звіт за робочий день</h1>
        <div class="subtitle">Дата: {html.escape(work_date)}</div>

        <div class="kpi-container">
            <div class="kpi-card">
                <div class="kpi-label">Відпрацьовано</div>
                <div class="kpi-value">{fmt_duration(total_work_min)}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label">Задач</div>
                <div class="kpi-value">{task_count}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label">Перерви</div>
                <div class="kpi-value">{fmt_duration(total_break_min)}</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label">Фокус дня</div>
                <div class="kpi-value">{focus_pct}%</div>
            </div>
        </div>

        {f'''
        <div class="highlight-box">
            <span class="highlight-title">Головна задача дня:</span> {html.escape(largest_task['title'])} ({fmt_duration(largest_task['duration_min'])})
        </div>
        ''' if largest_task else ''}

        {f'''
        <div class="chart-container">
            <img src="{chart_data_uri}" alt="Розподіл задач">
        </div>
        ''' if chart_data_uri else ''}

        <h3>Деталізація задач</h3>
        <table>
            <thead>
                <tr>
                    <th style="width: 5%;">#</th>
                    <th style="width: 20%;">Інтервал</th>
                    <th style="width: 40%;">Задача</th>
                    <th style="width: 15%;">Тип</th>
                    <th style="width: 10%;">Час</th>
                    <th style="width: 10%;">Частка</th>
                </tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
            <tfoot>
                <tr>
                    <td colspan="4">Всього (робота)</td>
                    <td>{fmt_duration(total_work_min)}</td>
                    <td>{total_share_str}</td>
                </tr>
            </tfoot>
        </table>
    </body>
    </html>
    """

    pdf_bytes = HTML(string=html_content).write_pdf()
    return pdf_bytes
