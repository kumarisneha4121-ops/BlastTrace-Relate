"""Read the persistent graph from Relate and draw it with matplotlib."""
from math import cos, sin, tau
from graph_manager import GraphManager, GRAPH_PATH


def show_graph():
    if not GRAPH_PATH.exists():
        print("No graph database found! Run the pipeline first.")
        return
    import matplotlib.pyplot as plt
    graph = GraphManager("ebikes-lwc")
    try:
        nodes = graph.iter_nodes()
        edges = graph.iter_edges()
    finally:
        graph.close()
    if not nodes:
        print("Graph is empty.")
        return
    pos = {node: (cos(tau * i / len(nodes)), sin(tau * i / len(nodes)))
           for i, (node, _) in enumerate(nodes)}
    fig, ax = plt.subplots(figsize=(12, 8))
    ax.set_title("BlastTrace Dependency Graph", fontsize=16)
    for source, target, data in edges:
        x, y = pos[source]
        tx, ty = pos[target]
        ax.annotate("", xy=(tx, ty), xytext=(x, y),
                    arrowprops={"arrowstyle": "->", "color": "gray", "shrinkA": 12, "shrinkB": 12})
    for node, _ in nodes:
        x, y = pos[node]
        ax.scatter(x, y, s=1200, color="lightblue", zorder=3)
        ax.text(x, y, node, ha="center", va="center", fontsize=8, zorder=4)
    ax.set(xlim=(-1.35, 1.35), ylim=(-1.35, 1.35), aspect="equal")
    ax.axis("off")
    plt.show()


if __name__ == "__main__":
    show_graph()
