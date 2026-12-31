import plotly.graph_objects as go

MINT = "#39f2bc"
RED = "#ff667e"


def chart(df, mode, ticks=False):
    fig = go.Figure()
    x = df.index
    if mode == "Candles":
        fig.add_candlestick(x=x, open=df.Open, high=df.High, low=df.Low, close=df.Close,
                            increasing_line_color=MINT, decreasing_line_color=RED, name="OHLC")
    elif mode == "Volume":
        fig.add_bar(x=x, y=df.Volume, marker_color=[MINT if v >= 0 else RED for v in df.Close.diff().fillna(0)], name="Shares")
    else:
        fig.add_scatter(x=x, y=df.Close, mode="lines" if len(df)>1 else "markers",
                        line=dict(color=MINT,width=2.6), name="Price" if ticks else "Close",
                        fill="tozeroy",fillgradient=dict(type="vertical",colorscale=[[0,"rgba(30,224,179,0)"],[1,"rgba(30,224,179,.34)"]]))
        for name,color in zip(["SMA 20","SMA 50"],["#63acff","#ffbb69"]):
            if name in df and df[name].count():
                fig.add_scatter(x=x,y=df[name],name=name,mode="lines",line=dict(color=color,width=1.8,dash="dash" if name=="SMA 20" else "dot"))
        lo,hi = df.min().min(),df.max().max()
        pad=max((hi-lo)*.12,.01)
        fig.update_yaxes(range=[lo-pad,hi+pad])
    fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",
                      height=380,margin=dict(l=8,r=12,t=15,b=85),hovermode="x unified",
                      font=dict(color="#c3d3e5"),legend=dict(orientation="h",y=-.23),
                      hoverlabel=dict(bgcolor="#142536"),dragmode="zoom")
    fig.update_xaxes(showgrid=False, rangeslider_visible=False,
                     tickformat="%H:%M" if ticks else "%d %b<br>%Y",nticks=5)
    fig.update_yaxes(title_text="Shares" if mode=="Volume" else "PKR", side="right",gridcolor="#213040",griddash="dot",zeroline=False)
    return fig
