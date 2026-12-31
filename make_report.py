"""Optional PDF export: python -m pip install reportlab, then python make_report.py."""
import json
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.pagesizes import A4
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from run import ROOT, LIMIT


def export(directory):
    evaluation = json.loads((directory / "evaluation.json").read_text())
    history = json.loads((directory / "improvement_log.json").read_text())
    names = ("baseline", "legacy", "trained")
    measures = [evaluation[name + "_metrics"] for name in names]
    doc = SimpleDocTemplate(str(directory / "design-note.pdf"), pagesize=A4,
                            leftMargin=20*mm, rightMargin=20*mm, topMargin=17*mm, bottomMargin=15*mm,
                            title="Teaching a news crossword to land at five or six")
    flow = []
    def paragraph(value, size=10.4, leading=14, color="#253536", bold=False, gap=5):
        style = ParagraphStyle("text", fontName="Helvetica-Bold" if bold else "Helvetica",
                               fontSize=size, leading=leading, textColor=colors.HexColor(color),
                               alignment=TA_LEFT, spaceAfter=gap)
        flow.append(Paragraph(escape(value), style))

    paragraph("DUBDUB  /  AI ENGINEER ASSIGNMENT", 9, 12, "#00695c", True)
    paragraph("Tuning a news crossword for five or six solves", 20, 25, bold=True)
    paragraph("How the two agents work", 13, 16, bold=True, gap=2)
    paragraph("The creator masks a word in a dated headline or a short passage from the same story. It prefers names and searches for eight distinct stories that cross legally inside a 9 by 9 grid. I chose fill-in-the-blank clues for verifiable wording. A generative clue writer could paraphrase more naturally, but would need a separate factuality check.")
    paragraph("What the creator learned", 13, 16, bold=True, gap=2)
    final_budget = list(evaluation["frozen_budget"].values())
    deep = [x["detail"] for x in final_budget]
    paragraph(f"Each reader starts with a 50% solve estimate for every clue type. After each round I update it to (hits + 1) / (attempts + 2). The creator picks the mix whose worst predicted score is closest to 5.5. It froze at {deep[0]} sports, {deep[1]} entertainment and {deep[2]} current-affairs details per puzzle.")
    paragraph("Training scores by round", 13, 16, bold=True, gap=3)
    paragraph("     |     ".join("R" + str(row["round"]) + "   " +
              " / ".join(str(row["solved"][p]) for p in LIMIT) for row in history), 10, 14)
    detail_counts = [sum(pair["detail"] for pair in row["used"].values()) for row in history]
    rates = history[-1]["estimated_rates"]
    def totals(group):
        correct = sum(reader[group]["correct"] for reader in rates.values())
        attempts = sum(reader[group]["attempted"] for reader in rates.values())
        return f"{correct}/{attempts}"

    paragraph(f"Detail slots by round were {', '.join(map(str, detail_counts))}. Readers solved "
              f"{totals('headline')} headline attempts, {totals('own_detail')} details in their field "
              f"and {totals('other_detail')} outside it. The creator used those differences to adjust difficulty.")
    paragraph("Same-day comparison on news held out of training", 13, 16, bold=True, gap=4)
    paragraph("The neutral control uses the same optimizer without updates. A second control keeps the original hand-set rates of 90%, 85% and 12%. All three use identical news, seeds and players.")
    rows = [["News date", "Neutral", "Hand-set", "Feedback"]]
    for i, day in enumerate(evaluation["final_dates"]):
        rows.append([day] + [" / ".join(str(evaluation[name][i][p]) for p in LIMIT) for name in names])
    rows.append(["In range"] + [f"{m['in_band']} / {m['plays']}" for m in measures])
    rows.append(["Mean distance"] + [str(m["mean_distance"]) for m in measures])
    rows.append(["Brier score"] + [f"{m['brier']:.6f}" for m in measures])
    table = Table(rows, colWidths=[45*mm, 40*mm, 40*mm, 40*mm], hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e3f0ed")),
                                ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
                                ("FONTSIZE", (0,0), (-1,-1), 10),
                                ("LINEBELOW", (0,-1), (-1,-1), .5, colors.HexColor("#87aaa3")),
                                ("BOTTOMPADDING", (0,0), (-1,-1), 4)]))
    flow.extend([table, Spacer(1,4)])
    paragraph("Scores are words solved out of eight, in sports / entertainment / current-affairs order.", 9, 12)
    def compare(metric, reference, sign):
        delta = sign * (measures[2][metric] - measures[reference][metric])
        return "beat" if delta > 0 else "trailed" if delta < 0 else "tied"

    paragraph(f"Feedback {compare('in_band',0,1)} the neutral control and {compare('in_band',1,1)} the hand-set control on the five-to-six target. Brier averages squared probability error on the same {evaluation['prediction_attempts']} attempts, counting identical puzzles once. Lower is better.")
    if "supplement" in evaluation:
        extra = evaluation["supplement"]
        checks = [extra[name + "_metrics"] for name in names]
        hits = ", ".join(f"{m['in_band']}/{m['plays']}" for m in checks)
        losses = ", ".join(f"{m['brier']:.4f}" for m in checks)
        paragraph("Separate check on December 21-23", 13, 16, bold=True, gap=2)
        paragraph(f"The submission dates above had already been examined. I chose three other dates before fetching them and kept the policies fixed. In the same column order, target counts were {hits}. Brier scores were {losses}. Three more days with one simulated player give limited evidence about future puzzles.")
    paragraph("Where the player differs from a person", 13, 16, bold=True, gap=2)
    paragraph("A specialist indexes the full article and reads headlines from the other desks. The player ranks candidates by matching nearby words, clue overlap and confirmed crossings. It has reliable textual recall, no world knowledge, one attempt per slot and instant correctness feedback. It cannot reason through a pun. Random success probabilities would be simpler, but would hide whether the clues were actually solvable.")
    doc.build(flow)


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=ROOT / "results")
    export(cli.parse_args().out)

