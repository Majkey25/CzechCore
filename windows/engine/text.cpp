#include "text.h"

#include <windows.h>

#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cwctype>
#include <regex>
#include <set>
#include <stdexcept>
#include <utility>

namespace czechcore {
namespace {

constexpr size_t kMaxModelTokens = 256;
constexpr size_t kMaxWordCodePoints = 100;

struct Span {
  size_t start;
  size_t end;
};

void append_utf8(std::string& output, uint32_t code_point) {
  if (code_point <= 0x7f) {
    output.push_back(static_cast<char>(code_point));
  } else if (code_point <= 0x7ff) {
    output.push_back(static_cast<char>(0xc0 | (code_point >> 6)));
    output.push_back(static_cast<char>(0x80 | (code_point & 0x3f)));
  } else if (code_point <= 0xffff) {
    output.push_back(static_cast<char>(0xe0 | (code_point >> 12)));
    output.push_back(static_cast<char>(0x80 | ((code_point >> 6) & 0x3f)));
    output.push_back(static_cast<char>(0x80 | (code_point & 0x3f)));
  } else if (code_point <= 0x10ffff) {
    output.push_back(static_cast<char>(0xf0 | (code_point >> 18)));
    output.push_back(static_cast<char>(0x80 | ((code_point >> 12) & 0x3f)));
    output.push_back(static_cast<char>(0x80 | ((code_point >> 6) & 0x3f)));
    output.push_back(static_cast<char>(0x80 | (code_point & 0x3f)));
  } else {
    throw std::invalid_argument("invalid Unicode code point");
  }
}

class JsonStringArrayParser final {
 public:
  explicit JsonStringArrayParser(std::string_view input) : input_(input) {}

  std::vector<std::string> parse() {
    skip_space();
    expect('[');
    skip_space();
    std::vector<std::string> values;
    if (consume(']')) {
      return values;
    }
    while (true) {
      values.push_back(parse_string());
      skip_space();
      if (consume(']')) {
        break;
      }
      expect(',');
      skip_space();
    }
    skip_space();
    if (position_ != input_.size()) {
      throw std::invalid_argument("trailing vocabulary JSON data");
    }
    return values;
  }

 private:
  std::string parse_string() {
    expect('"');
    std::string output;
    while (position_ < input_.size()) {
      const unsigned char value = static_cast<unsigned char>(input_[position_++]);
      if (value == '"') {
        return output;
      }
      if (value < 0x20) {
        throw std::invalid_argument("control character in vocabulary JSON");
      }
      if (value != '\\') {
        output.push_back(static_cast<char>(value));
        continue;
      }
      if (position_ >= input_.size()) {
        throw std::invalid_argument("incomplete vocabulary JSON escape");
      }
      const char escaped = input_[position_++];
      switch (escaped) {
        case '"':
        case '\\':
        case '/':
          output.push_back(escaped);
          break;
        case 'b':
          output.push_back('\b');
          break;
        case 'f':
          output.push_back('\f');
          break;
        case 'n':
          output.push_back('\n');
          break;
        case 'r':
          output.push_back('\r');
          break;
        case 't':
          output.push_back('\t');
          break;
        case 'u':
          append_utf8(output, parse_hex_quad());
          break;
        default:
          throw std::invalid_argument("invalid vocabulary JSON escape");
      }
    }
    throw std::invalid_argument("unterminated vocabulary JSON string");
  }

  uint32_t parse_hex_quad() {
    if (position_ + 4 > input_.size()) {
      throw std::invalid_argument("incomplete vocabulary Unicode escape");
    }
    uint32_t value = 0;
    for (int index = 0; index < 4; ++index) {
      const char digit = input_[position_++];
      value <<= 4;
      if (digit >= '0' && digit <= '9') {
        value += static_cast<uint32_t>(digit - '0');
      } else if (digit >= 'a' && digit <= 'f') {
        value += static_cast<uint32_t>(digit - 'a' + 10);
      } else if (digit >= 'A' && digit <= 'F') {
        value += static_cast<uint32_t>(digit - 'A' + 10);
      } else {
        throw std::invalid_argument("invalid vocabulary Unicode escape");
      }
    }
    return value;
  }

  void skip_space() {
    while (position_ < input_.size()
           && std::isspace(static_cast<unsigned char>(input_[position_])) != 0) {
      ++position_;
    }
  }

  bool consume(char value) {
    if (position_ < input_.size() && input_[position_] == value) {
      ++position_;
      return true;
    }
    return false;
  }

  void expect(char value) {
    if (!consume(value)) {
      throw std::invalid_argument("invalid vocabulary JSON array");
    }
  }

  std::string_view input_;
  size_t position_ = 0;
};

bool has_character_type(wchar_t value, WORD mask) {
  WORD type = 0;
  return GetStringTypeW(CT_CTYPE1, &value, 1, &type) != 0 && (type & mask) != 0;
}

bool is_punctuation(wchar_t value) {
  if ((value >= L'!' && value <= L'/') || (value >= L':' && value <= L'@')
      || (value >= L'[' && value <= L'`') || (value >= L'{' && value <= L'~')) {
    return true;
  }
  return has_character_type(value, C1_PUNCT);
}

bool is_control(wchar_t value) {
  if (value == L'\t' || value == L'\n' || value == L'\r') {
    return false;
  }
  return value == L'\0' || has_character_type(value, C1_CNTRL);
}

bool is_word(wchar_t value) {
  return value == L'_' || has_character_type(value, C1_ALPHA | C1_DIGIT);
}

size_t url_end(std::wstring_view text, size_t end) {
  constexpr std::wstring_view delimiters = L"\"„“‚‘«»<>{}”’";
  // Keep paired brackets in IPv6 addresses, paths and queries. An outer closer ends the URL.
  std::wstring closing;
  for (; end < text.size(); ++end) {
    const wchar_t value = text[end];
    if (has_character_type(value, C1_SPACE) || delimiters.find(value) != std::wstring_view::npos) {
      break;
    }
    if (value == L'(' || value == L'[') {
      closing.push_back(value == L'(' ? L')' : L']');
    } else if (value == L')' || value == L']') {
      if (closing.empty() || closing.back() != value) {
        break;
      }
      closing.pop_back();
    }
  }
  return end;
}

std::vector<Span> protected_spans(std::wstring_view text) {
  const bool filenames_only = text.find_first_of(L":@0123456789") == std::wstring_view::npos;
  if (filenames_only && (text.size() < 4 || text.find(L'.') >= text.size() - 2)) {
    return {};
  }
  static const std::wregex pattern(
      LR"(([Hh][Tt][Tt][Pp][Ss]?://)|)"
      LR"([\w.+-]+@[\w-]+(?:\.[\w-]+)+|)"
      // Exclude vowels and syllabic r/l so "doma.je" and "např.vlk" can split.
      LR"(([\w-]+(?:\.[a-z0-9_]+)*\.[bcdfghjkmnpqstvwxz]{2,}(?![\w-]|\.\w|://))|)"
      LR"(v?[0-9]+(?:\.[0-9]+){2,})");
  constexpr std::wstring_view punctuation = L".,;:!?…";
  std::vector<Span> spans;
  std::wcmatch match;
  for (size_t start = 0; start < text.size(); ++start) {
    // Avoid rescanning long runs of digits, dots and hyphens from every position.
    const bool inside_name = start > 0 && (text[start - 1] == L'.' || text[start - 1] == L'-');
    if ((start > 0 && is_word(text[start - 1]))
        || (filenames_only && (inside_name || (text[start] != L'-' && !is_word(text[start]))))
        || !std::regex_search(text.data() + start, text.data() + text.size(), match, pattern,
                              std::regex_constants::match_continuous)) {
      continue;
    }
    size_t end = start + static_cast<size_t>(match.length());
    if (match[1].matched) {
      const size_t offset = url_end(text, end);
      if (offset == end) {
        continue;
      }
      end = text.find_last_not_of(punctuation, offset - 1) + 1;
      if (start > 0 && text[start - 1] == L'\'' && text[end - 1] == L'\'') {
        end = text.find_last_not_of(punctuation, end - 2) + 1;
      }
    } else if ((end < text.size() && is_word(text[end])) || (match[2].matched && inside_name)) {
      continue;
    }
    spans.push_back({start, end});
    start = end - 1;
  }
  return spans;
}

std::multiset<std::wstring_view> protected_literals(std::wstring_view text) {
  std::multiset<std::wstring_view> literals;
  for (const Span span : protected_spans(text)) {
    literals.insert(text.substr(span.start, span.end - span.start));
  }
  return literals;
}

size_t code_point_count(std::wstring_view value) {
  size_t count = 0;
  for (size_t index = 0; index < value.size(); ++index) {
    if (IS_HIGH_SURROGATE(value[index]) && index + 1 < value.size()
        && IS_LOW_SURROGATE(value[index + 1])) {
      ++index;
    }
    ++count;
  }
  return count;
}

size_t previous_code_point(std::wstring_view value, size_t index) {
  --index;
  if (index > 0 && IS_LOW_SURROGATE(value[index]) && IS_HIGH_SURROGATE(value[index - 1])) {
    --index;
  }
  return index;
}

std::vector<std::wstring> basic_tokens(std::wstring_view text) {
  std::vector<std::wstring> tokens;
  std::wstring current;
  const auto flush = [&tokens, &current]() {
    if (!current.empty()) {
      tokens.push_back(std::move(current));
      current.clear();
    }
  };
  for (size_t index = 0; index < text.size(); ++index) {
    const wchar_t value = text[index];
    if (is_control(value)) {
      continue;
    }
    if (std::iswspace(value) != 0) {
      flush();
      continue;
    }
    if (is_punctuation(value)) {
      flush();
      tokens.emplace_back(1, value);
      continue;
    }
    current.push_back(value);
    if (IS_HIGH_SURROGATE(value) && index + 1 < text.size()
        && IS_LOW_SURROGATE(text[index + 1])) {
      current.push_back(text[++index]);
    }
  }
  flush();
  return tokens;
}

}  // namespace

std::wstring utf8_to_utf16(std::string_view value) {
  if (value.empty()) {
    return {};
  }
  const int size = MultiByteToWideChar(
      CP_UTF8, MB_ERR_INVALID_CHARS, value.data(), static_cast<int>(value.size()), nullptr, 0);
  if (size <= 0) {
    throw std::invalid_argument("invalid UTF-8 text");
  }
  std::wstring result(static_cast<size_t>(size), L'\0');
  if (MultiByteToWideChar(
          CP_UTF8,
          MB_ERR_INVALID_CHARS,
          value.data(),
          static_cast<int>(value.size()),
          result.data(),
          size)
      != size) {
    throw std::runtime_error("UTF-8 conversion failed");
  }
  return result;
}

std::string utf16_to_utf8(std::wstring_view value) {
  if (value.empty()) {
    return {};
  }
  const int size = WideCharToMultiByte(
      CP_UTF8,
      WC_ERR_INVALID_CHARS,
      value.data(),
      static_cast<int>(value.size()),
      nullptr,
      0,
      nullptr,
      nullptr);
  if (size <= 0) {
    throw std::invalid_argument("invalid UTF-16 text");
  }
  std::string result(static_cast<size_t>(size), '\0');
  if (WideCharToMultiByte(
          CP_UTF8,
          WC_ERR_INVALID_CHARS,
          value.data(),
          static_cast<int>(value.size()),
          result.data(),
          size,
          nullptr,
          nullptr)
      != size) {
    throw std::runtime_error("UTF-16 conversion failed");
  }
  return result;
}

size_t current_sentence_start(std::wstring_view text, bool possibly_truncated) {
  size_t start = 0;
  // Punctuation inside a clipped token cannot establish a sentence boundary.
  if (possibly_truncated) {
    while (start < text.size() && std::iswspace(text[start]) == 0) {
      ++start;
    }
  }
  if (text.size() > 1) {
    const auto spans = protected_spans(text);
    for (size_t index = text.size() - 1; index-- > start;) {
      const wchar_t value = text[index];
      // Splitting a filename here would turn its extension into a standalone word.
      if (value == L'.' && index > 0 && is_word(text[index - 1]) && is_word(text[index + 1])) {
        continue;
      }
      if ((value == L'.' || value == L'!' || value == L'?' || value == L'\n')
          && std::ranges::none_of(spans, [index](Span span) {
               return span.start <= index && index < span.end;
             })) {
        start = index + 1;
        break;
      }
    }
  }
  while (start < text.size() && std::iswspace(text[start]) != 0) {
    ++start;
  }
  return start;
}

std::optional<std::string> remove_adjacent_duplicate(std::string_view source) {
  std::vector<Span> words;
  size_t position = 0;
  while (position < source.size()) {
    while (position < source.size()
           && std::isspace(static_cast<unsigned char>(source[position])) != 0) {
      ++position;
    }
    const size_t start = position;
    while (position < source.size()
           && std::isspace(static_cast<unsigned char>(source[position])) == 0) {
      ++position;
    }
    if (start != position) {
      words.push_back({start, position});
    }
  }

  std::optional<std::string> repaired;
  for (size_t index = 1; index < words.size(); ++index) {
    const auto first = source.substr(words[index - 1].start, words[index - 1].end - words[index - 1].start);
    const auto second = source.substr(words[index].start, words[index].end - words[index].start);
    if (first != second) {
      continue;
    }
    if (repaired.has_value()) {
      return std::nullopt;
    }
    repaired = std::string(source.substr(0, words[index - 1].end))
        + std::string(source.substr(words[index].end));
  }
  if (repaired && !preserves_protected_text(source, *repaired)) {
    return std::nullopt;
  }
  return repaired;
}

bool preserves_protected_text(std::string_view source, std::string_view candidate) {
  if (source == candidate) {
    return true;
  }
  const auto source_text = utf8_to_utf16(source);
  const auto required = protected_literals(source_text);
  if (required.empty()) {
    return true;
  }
  const auto candidate_text = utf8_to_utf16(candidate);
  return std::ranges::includes(protected_literals(candidate_text), required);
}

WordPieceTokenizer WordPieceTokenizer::from_json(std::string_view json) {
  std::vector<std::string> values = JsonStringArrayParser(json).parse();
  return WordPieceTokenizer(std::unordered_set<std::string>(values.begin(), values.end()));
}

WordPieceTokenizer::WordPieceTokenizer(std::unordered_set<std::string> vocabulary)
    : vocabulary_(std::move(vocabulary)) {
  for (const std::string_view required : {"[CLS]", "[SEP]", "[UNK]"}) {
    if (!vocabulary_.contains(std::string(required))) {
      throw std::invalid_argument("missing required vocabulary token");
    }
  }
}

std::vector<std::string> WordPieceTokenizer::encode(std::string_view text) const {
  std::vector<std::string> output{"[CLS]"};
  for (const std::wstring& word : basic_tokens(utf8_to_utf16(text))) {
    std::vector<std::string> pieces = word_pieces(word);
    if (output.size() + pieces.size() + 1 > kMaxModelTokens) {
      throw std::invalid_argument("input exceeds model position limit");
    }
    output.insert(output.end(), pieces.begin(), pieces.end());
  }
  output.emplace_back("[SEP]");
  return output;
}

std::string WordPieceTokenizer::decode(const std::vector<std::string>& tokens) const {
  std::string output;
  for (const std::string& token : tokens) {
    if (token == "[PAD]" || token == "[CLS]" || token == "[SEP]" || token == "[MASK]") {
      continue;
    }
    if (token.starts_with("##")) {
      output += token.substr(2);
    } else if (is_punctuation_token(token)) {
      output += token;
    } else {
      if (!output.empty()) {
        output.push_back(' ');
      }
      output += token;
    }
  }
  return output;
}

std::vector<std::string> WordPieceTokenizer::word_pieces(std::wstring_view word) const {
  const std::string whole = utf16_to_utf8(word);
  if (vocabulary_.contains(whole)) {
    return {whole};
  }
  if (code_point_count(word) > kMaxWordCodePoints) {
    return {"[UNK]"};
  }

  std::vector<std::string> pieces;
  size_t start = 0;
  while (start < word.size()) {
    std::optional<std::pair<std::string, size_t>> matched;
    size_t end = word.size();
    while (end > start) {
      std::string candidate = utf16_to_utf8(word.substr(start, end - start));
      if (start != 0) {
        candidate.insert(0, "##");
      }
      if (vocabulary_.contains(candidate)) {
        matched = std::pair(std::move(candidate), end);
        break;
      }
      end = previous_code_point(word, end);
    }
    if (!matched.has_value()) {
      return {"[UNK]"};
    }
    pieces.push_back(std::move(matched->first));
    start = matched->second;
  }
  return pieces;
}

bool WordPieceTokenizer::is_punctuation_token(std::string_view token) const {
  const std::wstring value = utf8_to_utf16(token);
  return code_point_count(value) == 1 && is_punctuation(value.front());
}

}  // namespace czechcore
