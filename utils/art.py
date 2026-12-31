"""A small decorative chart using the displayed range only."""


from base64 import b64encode


def sparkline(prices):
    if len(prices) < 2:
        return ""
    lo, hi = prices.min(), prices.max()
    scale = max(hi - lo, .001)
    points = " ".join(f"{i*320/(len(prices)-1):.2f},{80-70*(v-lo)/scale:.2f}"
                      for i, v in enumerate(prices))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 100">'
            f'<polygon points="0,100 {points} 320,100" fill="#48edbd" opacity=".10"/>'
            f'<polyline points="{points}" stroke="#61ebcb" fill="none" stroke-width="1.7"/></svg>')
    encoded = b64encode(svg.encode()).decode()
    return f'<img class="spark" alt="" src="data:image/svg+xml;base64,{encoded}">'
