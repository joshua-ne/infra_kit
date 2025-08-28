from db.op.object_op_sw import get_db_client


def create_index():
    client = get_db_client()
    db = client['reading_club']
    collection = db['book_pdf_base64s_chunks']
    index_name = collection.create_index([('chunk_index', 1)])
    print("Index created:", index_name)

    print(f"\n当前所有indexes：")
    indexes = collection.list_indexes()
    for index in indexes:
        print(index)


if __name__ == "__main__":
    create_index()
