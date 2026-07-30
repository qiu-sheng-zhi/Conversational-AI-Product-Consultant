from langchain_text_splitters import RecursiveCharacterTextSplitter


def build_knowledge_splitter(
    chunk_size: int = 500,
    chunk_overlap: int = 80,
) -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        keep_separator=True,
        is_separator_regex=True,
        separators=[
            r"(?<=[。！？!?；;])",
            r"(?<=\n)",
            r"(?<=[，,])",
            r"\s+",
        ],
    )
