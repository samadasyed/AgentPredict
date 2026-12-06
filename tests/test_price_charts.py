import json
import re
from datetime import UTC, datetime, timedelta

from agentpredict.web import charts

T0 = datetime(2026, 12, 1, 12, 5, tzinfo=UTC)


def line(*values, every=timedelta(hours=6)):
    return [(T0 + i * every, v) for i, v in enumerate(values)]


def test_hourly_keeps_the_last_point_of_each_hour_in_order():
    points = [(T0, 0.50), (T0 + timedelta(minutes=20), 0.52), (T0 + timedelta(hours=1), 0.55)]
    assert charts.hourly(points) == [points[1], points[2]]


def test_price_chart_draws_market_and_model_on_one_axis():
    market = line(0.50, 0.58, 0.57, 0.61, 0.57)
    model = [(T0 + timedelta(hours=13), 0.47), (T0 + timedelta(hours=20), 0.45)]
    svg = str(charts.price_chart(market, model, name_a="Ali <Alpha>", model_label="Model v1"))
    assert svg.count("<polyline") == 2 and 'class="series model"' in svg and 'class="area"' in svg
    assert "Ali &lt;Alpha&gt;" in svg and "<Alpha>" not in svg                # names are escaped
    assert "Polymarket <b>57%</b>" in svg and "Model v1 <b>45%</b>" in svg    # latest of each, labelled
    ticks = re.findall(r">(\d+)%</text>", svg)
    assert ticks == ["40", "50", "60", "70"]                                   # covers both lines and 50%
    assert 'class="grid even"' in svg                                          # the even-money line
    assert ">Dec 2<" in svg

    hover = json.loads(re.search(r'data-hover="([^"]+)"', svg).group(1).replace("&#34;", '"'))
    assert len(hover) == 5 and hover[0]["t"] == "Dec 1, 12:05 UTC"            # before the model existed
    assert hover[-1] == {**hover[-1], "v": "57%", "t": "Dec 2, 12:05 UTC · Model v1 45%"}


def test_price_chart_needs_a_line_and_survives_without_a_model():
    assert charts.price_chart(line(0.5), [], name_a="A") == ""
    svg = str(charts.price_chart(line(0.30, 0.31), [], name_a="A"))
    assert svg.count("<polyline") == 1 and "Model" not in svg
    assert re.findall(r">(\d+)%</text>", svg) == ["20", "30", "40", "50", "60"]


def test_sparkline_says_in_words_what_it_draws():
    svg = str(charts.sparkline(line(0.52, 0.55, 0.61), name_a="Ali Alpha"))
    assert 'aria-label="Market price for Ali Alpha since Dec 1: 52% to 61%, up 9 points"' in svg
    flat = str(charts.sparkline(line(0.40, 0.41, 0.40), name_a="A"))
    assert "unchanged" in flat
    ys = [float(pair.split(",")[1]) for pair in re.search(r'points="([^"]+)"', flat).group(1).split()]
    assert max(ys) - min(ys) < 4                                               # a quiet market looks quiet
    assert charts.sparkline(line(0.4), name_a="A") == ""
