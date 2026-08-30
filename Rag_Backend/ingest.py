from backend import model, chroma_client
from pypdf import PdfReader
import numpy as np

def process_pdf(file_path: str):
    try:
        collection = chroma_client.get_or_create_collection(name = "My_First_Rag")

        ## extract the text
        text = ""
        reader = PdfReader(file_path)
        for page in reader.pages:
            text+= page.extract_text()
        master_text = text.split(".")
        master_text.pop()
        current_chunk = ""
        final_chunk = []
        current_chunk +=master_text[0]
        for i in range(1,len(master_text)):
            x = model.encode(master_text[i-1])
            y = model.encode(master_text[i])
            similarity = np.dot(x,y)
            if similarity >= 0.85:
                current_chunk +=". " + master_text[i]
            else:
                final_chunk.append(current_chunk)
                current_chunk = master_text[i]
        final_chunk.append(current_chunk)
        embeddings = model.encode(final_chunk)


        id = [f"id{i}" for i in range(len(final_chunk))]
        collection.add(embeddings = embeddings.tolist(), documents = final_chunk, ids = id)
        return {"status": "Sucess", "total_chunks": len(final_chunk)}
    except Exception as e:
        return {"status": "error", "message" : str(e)}
