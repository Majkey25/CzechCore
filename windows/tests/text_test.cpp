#include "text.h"

#include <fstream>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {

void require(bool condition) {
  if (!condition) {
    throw std::runtime_error("Windows text test failed");
  }
}

}  // namespace

int main(int argc, char** argv) {
  using czechcore::WordPieceTokenizer;

  const std::string unicode = "Příliš 👨‍👩‍👧";
  require(czechcore::utf16_to_utf8(czechcore::utf8_to_utf16(unicode)) == unicode);

  const auto repair = czechcore::remove_adjacent_duplicate("To je je problém.");
  require(repair.has_value());
  require(*repair == "To je problém.");
  require(!czechcore::remove_adjacent_duplicate("Když přišel domů.").has_value());
  require(!czechcore::remove_adjacent_duplicate("Viz https://x.cz/a https://x.cz/a dál."));

  const std::wstring_view context = L"Hotovo. Viz https://x.cz/docs?q=čaj.";
  require(context.substr(czechcore::current_sentence_start(context)) == L"Viz https://x.cz/docs?q=čaj.");
  const std::wstring_view following = L"Viz https://x.cz/a. Další.";
  require(following.substr(czechcore::current_sentence_start(following)) == L"Další.");
  require(czechcore::current_sentence_start(std::wstring(511, L'1') + L".") == 0);

  const std::wstring_view command = L"Hotovo. Spusť run.sh sh prosím.";
  const auto current = command.substr(czechcore::current_sentence_start(command));
  require(!czechcore::remove_adjacent_duplicate(czechcore::utf16_to_utf8(current)));
  require(current == L"Spusť run.sh sh prosím.");
  const std::wstring_view archive = L"Viz příklad.tar.gz gz gz níže.";
  require(czechcore::current_sentence_start(archive) == 0);
  require(czechcore::remove_adjacent_duplicate(czechcore::utf16_to_utf8(archive))
          == "Viz příklad.tar.gz gz níže.");
  const std::wstring_view after_file = L"Spusť run.sh. To je je problém.";
  require(after_file.substr(czechcore::current_sentence_start(after_file)) == L"To je je problém.");

  const std::wstring url = L"https://x.cz/" + std::wstring(512, L'a') + L"?je";
  const std::wstring sentence = url + L" je platný.";
  const auto clipped = std::wstring_view(sentence).substr(sentence.size() - 512);
  const auto partial = clipped.substr(czechcore::current_sentence_start(clipped, true));
  require(!czechcore::remove_adjacent_duplicate(czechcore::utf16_to_utf8(partial)));
  require(partial == L"je platný.");

  const std::wstring next = url + L" už neplatí. To je je problém.";
  const auto tail = std::wstring_view(next).substr(next.size() - 512);
  const auto complete = tail.substr(czechcore::current_sentence_start(tail, true));
  require(complete == L"To je je problém.");
  require(czechcore::remove_adjacent_duplicate(czechcore::utf16_to_utf8(complete)) == "To je problém.");

  const auto tokenizer = WordPieceTokenizer::from_json(
      R"(["[PAD]","[CLS]","[SEP]","[UNK]","Když","přišel","domů","šel","spát",".",",","pro","##blém"])");
  require(tokenizer.encode("Když přišel domů šel spát.") ==
          std::vector<std::string>({"[CLS]", "Když", "přišel", "domů", "šel", "spát", ".", "[SEP]"}));
  require(tokenizer.encode("problém, neznámé") ==
          std::vector<std::string>({"[CLS]", "pro", "##blém", ",", "[UNK]", "[SEP]"}));
  require(tokenizer.decode({"Když", "přišel", "domů", ",", "šel", "spát", "."}) ==
          "Když přišel domů, šel spát.");

  require(czechcore::preserves_protected_text(
      "Kontakt majkey25@example.cz, verze v1.2.3.",
      "Kontakt majkey25@example.cz, verze v1.2.3."));
  require(!czechcore::preserves_protected_text(
      "Kontakt majkey25@example.cz, verze v1.2.3.",
      "Kontakt majkey25@ example. cz, verze v1. 2. 3."));

  require(argc == 2);
  std::ifstream cases(argv[1]);
  require(cases.peek() != std::char_traits<char>::eof());
  std::string line;
  while (std::getline(cases, line)) {
    const auto first = line.find('\t');
    require(first != std::string::npos);
    const auto second = line.find('\t', first + 1);
    require(second != std::string::npos && line.find('\t', second + 1) == std::string::npos);
    const auto expected = line.substr(0, first);
    require(expected == "accept" || expected == "reject");
    const auto source = line.substr(first + 1, second - first - 1);
    const auto candidate = line.substr(second + 1);
    if (czechcore::preserves_protected_text(source, candidate) != (expected == "accept")) {
      std::cerr << line << '\n';
      return 1;
    }
  }
  require(cases.eof());
  return 0;
}
