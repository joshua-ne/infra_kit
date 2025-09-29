from infra_kit.db.op.db_connection import (
    MONGO_DB_NAME,
    get_db_client,
    release_db_client,
)


def create_index():
    client = get_db_client()
    db = client[MONGO_DB_NAME]
    collection = db['book_pdf_base64s_chunks']
    index_name = collection.create_index([('doc_id', 1), ('chunk_index', 1)], unique=True)
    print("Index created:", index_name)

    single_index = collection.create_index([('doc_id', 1)], name='doc_id_only')
    print("Index created:", single_index)

    print(f"\n当前所有indexes：")
    indexes = collection.list_indexes()
    for index in indexes:
        print(index)

    release_db_client(client)


if __name__ == "__main__":
    create_index()
