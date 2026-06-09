from __future__ import annotations


def parse_policy_markdown(markdown_text: str) -> list[dict]:
    lines = markdown_text.splitlines()
    chunks = []
    
    current_h2 = ""
    current_h3 = ""
    current_content = []
    
    def add_chunk():
        content_str = "\n".join(current_content).strip()
        if content_str or current_h3:
            if not current_h2:
                return
            
            rendered_lines = []
            rendered_lines.append(f"## {current_h2}")
            if current_h3:
                rendered_lines.append(f"### {current_h3}")
            if content_str:
                rendered_lines.append(content_str)
            rendered_text = "\n".join(rendered_lines)
            
            if current_h3:
                citation = f"{current_h2} > {current_h3}"
            else:
                citation = current_h2
                
            chunks.append({
                "section_h2": current_h2,
                "section_h3": current_h3,
                "citation": citation,
                "rendered_text": rendered_text
            })
            
    for line in lines:
        if line.startswith("## "):
            add_chunk()
            current_h2 = line[3:].strip()
            current_h3 = ""
            current_content = []
        elif line.startswith("### "):
            add_chunk()
            current_h3 = line[4:].strip()
            current_content = []
        else:
            current_content.append(line)
            
    add_chunk()
    return chunks

