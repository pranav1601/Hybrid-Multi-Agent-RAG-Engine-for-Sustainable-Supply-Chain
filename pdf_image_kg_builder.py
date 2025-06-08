import fitz  # PyMuPDF
doc = fitz.open("official_data/2023-annual-report.pdf")
pages = set()

for page_index in range(len(doc)):
    page = doc[page_index]
    # Get clusters of drawings (vector graphics) on the page
    graph_rects = page.cluster_drawings()  # returns list of Rects for each cluster

    if graph_rects:
        pages.add(page_index)
        # Save each detected graph cluster as a JPEG
        for j, rect in enumerate(graph_rects, start=1):
            # Increase resolution for clarity (e.g., 2x zoom or 300 DPI)
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=rect)  
            # pix.save(f"latest_thermo/page_{page_index+1}_graph_{j}.jpg")

print(pages)