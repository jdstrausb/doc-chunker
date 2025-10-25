import re
import os
from typing import List, Tuple
from pathlib import Path

class DocumentChunker:
    def __init__(self, min_chunk_size: int = 2000, max_chunk_size: int = 4000, overlap: int = 200):
        """
        Initialize the document chunker.
        
        Args:
            min_chunk_size: Minimum words per chunk
            max_chunk_size: Maximum words per chunk
            overlap: Number of words to overlap between chunks for context continuity
        """
        self.min_chunk_size = min_chunk_size
        self.max_chunk_size = max_chunk_size
        self.overlap = overlap
    
    def count_words(self, text: str) -> int:
        """Count words in text, handling various word boundaries properly."""
        # Split on whitespace and filter out empty strings
        words = [word for word in re.split(r'\s+', text.strip()) if word]
        return len(words)
    
    def read_file(self, file_path: str) -> str:
        """Read file content, handling different encodings."""
        try:
            with open(file_path, 'r', encoding='utf-8') as file:
                return file.read()
        except UnicodeDecodeError:
            # Fallback to latin-1 if utf-8 fails
            with open(file_path, 'r', encoding='latin-1') as file:
                return file.read()
    
    def split_into_sentences(self, text: str) -> List[str]:
        """Split text into sentences while preserving sentence boundaries."""
        # Improved sentence splitting that handles common abbreviations
        sentence_endings = r'[.!?]+(?:\s|$)'
        sentences = re.split(f'({sentence_endings})', text)
        
        # Rejoin sentences with their endings
        result = []
        i = 0
        while i < len(sentences):
            if i + 1 < len(sentences) and re.match(sentence_endings, sentences[i + 1]):
                result.append(sentences[i] + sentences[i + 1])
                i += 2
            else:
                if sentences[i].strip():
                    result.append(sentences[i])
                i += 1
        
        return [s.strip() for s in result if s.strip()]
    
    def chunk_text_even_split(self, text: str, num_chunks: int) -> List[dict]:
        """
        Split text into a specified number of roughly equal chunks.
        
        Args:
            text: Text to chunk
            num_chunks: Desired number of chunks
            
        Returns:
            List of dictionaries with chunk info
        """
        sentences = self.split_into_sentences(text)
        total_words = self.count_words(text)
        target_words_per_chunk = total_words // num_chunks
        
        chunks = []
        current_chunk = []
        current_word_count = 0
        chunk_number = 1
        
        # Calculate sentence word counts once
        sentence_word_counts = [self.count_words(sentence) for sentence in sentences]
        
        i = 0
        while i < len(sentences) and chunk_number <= num_chunks:
            sentence = sentences[i]
            sentence_word_count = sentence_word_counts[i]
            
            # For the last chunk, add all remaining sentences
            if chunk_number == num_chunks:
                current_chunk.extend(sentences[i:])
                current_word_count += sum(sentence_word_counts[i:])
                break
            
            # If adding this sentence gets us close to target, decide whether to include it
            if current_word_count + sentence_word_count >= target_words_per_chunk:
                # Calculate distances to target for both options
                distance_with = abs((current_word_count + sentence_word_count) - target_words_per_chunk)
                distance_without = abs(current_word_count - target_words_per_chunk)
                
                # Include sentence if it gets us closer to target
                if distance_with <= distance_without:
                    current_chunk.append(sentence)
                    current_word_count += sentence_word_count
                    i += 1
                
                # Finalize current chunk
                if current_chunk:
                    chunk_text = ' '.join(current_chunk)
                    chunks.append({
                        'chunk_number': chunk_number,
                        'text': chunk_text,
                        'word_count': current_word_count,
                        'start_preview': chunk_text[:100] + '...' if len(chunk_text) > 100 else chunk_text
                    })
                    chunk_number += 1
                    current_chunk = []
                    current_word_count = 0
            else:
                current_chunk.append(sentence)
                current_word_count += sentence_word_count
                i += 1
        
        # Handle any remaining content (shouldn't happen with even split logic)
        if current_chunk:
            chunk_text = ' '.join(current_chunk)
            chunks.append({
                'chunk_number': len(chunks) + 1,
                'text': chunk_text,
                'word_count': current_word_count,
                'start_preview': chunk_text[:100] + '...' if len(chunk_text) > 100 else chunk_text
            })
        
        return chunks

    def chunk_text(self, text: str) -> List[dict]:
        """
        Chunk text into optimal sizes for LLM context.
        
        Returns:
            List of dictionaries with chunk info including text, word_count, and chunk_number
        """
        sentences = self.split_into_sentences(text)
        chunks = []
        current_chunk = []
        current_word_count = 0
        chunk_number = 1
        
        for sentence in sentences:
            sentence_word_count = self.count_words(sentence)
            
            # If adding this sentence would exceed max_chunk_size
            if current_word_count + sentence_word_count > self.max_chunk_size:
                # Only create chunk if we have content and meet minimum size
                if current_chunk and current_word_count >= self.min_chunk_size:
                    chunk_text = ' '.join(current_chunk)
                    chunks.append({
                        'chunk_number': chunk_number,
                        'text': chunk_text,
                        'word_count': current_word_count,
                        'start_preview': chunk_text[:100] + '...' if len(chunk_text) > 100 else chunk_text
                    })
                    chunk_number += 1
                    
                    # Handle overlap - keep last few sentences for context
                    if self.overlap > 0 and len(current_chunk) > 1:
                        overlap_text = ' '.join(current_chunk[-2:])  # Keep last 2 sentences
                        overlap_words = self.count_words(overlap_text)
                        if overlap_words <= self.overlap:
                            current_chunk = current_chunk[-2:]
                            current_word_count = overlap_words
                        else:
                            current_chunk = []
                            current_word_count = 0
                    else:
                        current_chunk = []
                        current_word_count = 0
                
                # If single sentence is too large, split it further
                elif sentence_word_count > self.max_chunk_size:
                    # Split long sentence by clauses or word boundaries
                    words = sentence.split()
                    for i in range(0, len(words), self.max_chunk_size):
                        chunk_words = words[i:i + self.max_chunk_size]
                        chunk_text = ' '.join(chunk_words)
                        word_count = len(chunk_words)
                        
                        chunks.append({
                            'chunk_number': chunk_number,
                            'text': chunk_text,
                            'word_count': word_count,
                            'start_preview': chunk_text[:100] + '...' if len(chunk_text) > 100 else chunk_text
                        })
                        chunk_number += 1
                    continue
            
            # Add sentence to current chunk
            current_chunk.append(sentence)
            current_word_count += sentence_word_count
        
        # Handle remaining content
        if current_chunk and current_word_count >= self.min_chunk_size:
            chunk_text = ' '.join(current_chunk)
            chunks.append({
                'chunk_number': chunk_number,
                'text': chunk_text,
                'word_count': current_word_count,
                'start_preview': chunk_text[:100] + '...' if len(chunk_text) > 100 else chunk_text
            })
        
        return chunks
    
    def process_file_even_split(self, file_path: str, num_chunks: int) -> dict:
        """
        Process a file with even splitting into specified number of chunks.
        
        Args:
            file_path: Path to the file
            num_chunks: Number of chunks to create
            
        Returns:
            Dictionary with file info and evenly split chunks
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")
        
        text = self.read_file(file_path)
        total_words = self.count_words(text)
        chunks = self.chunk_text_even_split(text, num_chunks)
        
        return {
            'file_path': file_path,
            'file_size_bytes': os.path.getsize(file_path),
            'total_words': total_words,
            'total_chunks': len(chunks),
            'target_chunks': num_chunks,
            'avg_chunk_size': sum(chunk['word_count'] for chunk in chunks) / len(chunks) if chunks else 0,
            'chunks': chunks
        }

    def process_file(self, file_path: str) -> dict:
        """
        Process a file and return chunking results.
        
        Returns:
            Dictionary with file info and chunks
        """
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")
        
        text = self.read_file(file_path)
        total_words = self.count_words(text)
        chunks = self.chunk_text(text)
        
        return {
            'file_path': file_path,
            'file_size_bytes': os.path.getsize(file_path),
            'total_words': total_words,
            'total_chunks': len(chunks),
            'avg_chunk_size': sum(chunk['word_count'] for chunk in chunks) / len(chunks) if chunks else 0,
            'chunks': chunks
        }
    
    def save_chunks(self, chunks: List[dict], output_dir: str, base_filename: str):
        """Save chunks as separate files."""
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        
        for chunk in chunks:
            filename = f"{base_filename}_chunk_{chunk['chunk_number']:03d}.txt"
            filepath = os.path.join(output_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(f"Chunk {chunk['chunk_number']}\n")
                f.write(f"Word count: {chunk['word_count']}\n")
                f.write("-" * 50 + "\n\n")
                f.write(chunk['text'])
            
            print(f"Saved: {filepath} ({chunk['word_count']} words)")

# Example usage and utility functions
def analyze_document_even_split(file_path: str, num_chunks: int):
    """Analyze a document with even splitting into specified number of chunks."""
    chunker = DocumentChunker()
    
    try:
        result = chunker.process_file_even_split(file_path, num_chunks)
        
        print(f"Document Analysis (Even Split): {result['file_path']}")
        print(f"File size: {result['file_size_bytes']:,} bytes")
        print(f"Total words: {result['total_words']:,}")
        print(f"Target chunks: {result['target_chunks']}")
        print(f"Actual chunks: {result['total_chunks']}")
        print(f"Average chunk size: {result['avg_chunk_size']:.1f} words")
        print(f"Target chunk size: {result['total_words'] // num_chunks:.1f} words")
        print("\nChunk breakdown:")
        
        for chunk in result['chunks']:
            percentage = (chunk['word_count'] / result['total_words']) * 100
            print(f"  Chunk {chunk['chunk_number']}: {chunk['word_count']} words ({percentage:.1f}%)")
            print(f"    Preview: {chunk['start_preview']}")
        
        return result
        
    except Exception as e:
        print(f"Error processing file: {e}")
        return None

def analyze_document(file_path: str, min_size: int = 2000, max_size: int = 4000):
    """Analyze a document and print chunking statistics."""
    chunker = DocumentChunker(min_chunk_size=min_size, max_chunk_size=max_size)
    
    try:
        result = chunker.process_file(file_path)
        
        print(f"Document Analysis: {result['file_path']}")
        print(f"File size: {result['file_size_bytes']:,} bytes")
        print(f"Total words: {result['total_words']:,}")
        print(f"Total chunks: {result['total_chunks']}")
        print(f"Average chunk size: {result['avg_chunk_size']:.1f} words")
        print("\nChunk breakdown:")
        
        for chunk in result['chunks']:
            print(f"  Chunk {chunk['chunk_number']}: {chunk['word_count']} words")
            print(f"    Preview: {chunk['start_preview']}")
        
        return result
        
    except Exception as e:
        print(f"Error processing file: {e}")
        return None

def batch_process_directory(directory_path: str, output_dir: str = "chunks"):
    """Process all text files in a directory."""
    chunker = DocumentChunker()
    
    for file_path in Path(directory_path).glob("*.txt"):
        print(f"\nProcessing: {file_path}")
        try:
            result = chunker.process_file(str(file_path))
            base_name = file_path.stem
            chunker.save_chunks(result['chunks'], output_dir, base_name)
            print(f"Created {result['total_chunks']} chunks for {file_path.name}")
        except Exception as e:
            print(f"Error processing {file_path}: {e}")

if __name__ == "__main__":
    # Example usage
    file_path = input("Enter the path to your document: ").strip()
    
    if file_path and os.path.exists(file_path):
        # First show standard analysis
        print("=== STANDARD ANALYSIS (2000-4000 word chunks) ===")
        result = analyze_document(file_path)
        
        if result:
            # Ask if user wants to try even splitting
            try_even_split = input(f"\nTry even splitting instead? (y/n): ").lower().strip()
            
            if try_even_split == 'y':
                num_chunks = input("How many chunks do you want? ").strip()
                try:
                    num_chunks = int(num_chunks)
                    if num_chunks > 0:
                        print(f"\n=== EVEN SPLIT ANALYSIS ({num_chunks} chunks) ===")
                        even_result = analyze_document_even_split(file_path, num_chunks)
                        
                        if even_result:
                            # Let user choose which method to use for saving
                            method_choice = input(f"\nWhich method do you prefer?\n1. Standard chunking ({result['total_chunks']} chunks)\n2. Even split ({even_result['total_chunks']} chunks)\nEnter 1 or 2: ").strip()
                            
                            if method_choice == '2':
                                result = even_result
                                print("Using even split method for saving.")
                            else:
                                print("Using standard chunking method for saving.")
                    else:
                        print("Please enter a positive number.")
                except ValueError:
                    print("Please enter a valid number.")
            
            # Save chunks
            save_chunks = input(f"\nSave {result['total_chunks']} chunks as separate files? (y/n): ").lower().strip()
            if save_chunks == 'y':
                output_dir = input("Output directory (default: 'chunks'): ").strip() or "chunks"
                base_name = Path(file_path).stem
                
                chunker = DocumentChunker()
                chunker.save_chunks(result['chunks'], output_dir, base_name)
                print(f"\n{result['total_chunks']} chunks saved to {output_dir}/ directory")
    else:
        print("File not found or no file specified.")
        print("\nYou can also use the functions directly:")
        print("- analyze_document('path/to/file.txt')")
        print("- analyze_document_even_split('path/to/file.txt', num_chunks)")
        print("- batch_process_directory('path/to/directory')")
