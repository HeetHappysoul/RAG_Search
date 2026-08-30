from backend import model,chroma_client

def get_context(query:str):
    try:
        q_embed = model.encode(query)
        collection = chroma_client.get_collection(name = "My_first_rag")
        result = collection.query(query_embeddings =q_embed.tolist() ,n_results=3)
        ans = "\n\n".join(result['documents'][0])
        return {"status": "success", "context": ans}


    except Exception as e:
        return {"status": "error", "message":str(e)}

