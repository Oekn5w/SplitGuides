"""
Handle parsing a notes file into separate pages of notes.
"""
import os
from pathlib import Path

import bleach
import bleach.sanitizer
import bleach.css_sanitizer
import markdown
import re


PERMITTED_TAGS = {
    "p",
    "br",
    "del",
    "ins",
    "mark",
    "small",
    "sub",
    "sup",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "div",
    "img",
    "video",
    "source",
    "table",
    "thead",
    "tbody",
    "tr",
    "th",
    "td",
}

PERMITTED_ATTRIBUTES = {
    "*": ["class", "style", "href"],
    "img": ["src", "alt", "width", "height"],
    "video": [
        "autoplay",
        "controls",
        "height",
        "loop",
        "muted",
        "poster",
        "src",
        "width",
    ],
    "source": ["src", "type"],
}


PERMITTED_STYLES = {
    "background-color",
    "color",
    "font-family",
    "font-size",
    "font-weight",
    "text-align",
}


class Notes:
    """
    Class to handle notes and formatting

    Processing order is:
      Input -> Strip Comment lines (delimited by [ ])
            -> Split by separator
            -> Store
            [Render Call]
            -> Process
            -> Sanitize
            -> Render

    """

    def __init__(self, note_stream, separator="", splits_prev=0, splits_next=2, *, preprocessor=None):
        """
        Note_stream should be an iterable object providing notes line by line

        :param note_stream: iterable object providing notes
        :param separator: The separator between split segments (default blank line)
        :param preprocessor: Tool if there is preprocessing to do on the notes
                             This should be determined by the file extension
        """
        if isinstance(note_stream, str):
            raise TypeError(
                "Expected file-like object for note_stream, but received string. "
                "Use Notes.from_file for paths."
            )
        elif isinstance(note_stream, os.PathLike):
            raise TypeError(
                "Expected file-like object for note_stream, but received path-like object. "
                "Use Notes.from_file for paths."
            )

        self.preprocessor = preprocessor
        self.separator = separator
        self.splits_prev = splits_prev
        self.splits_next = splits_next

        if self.separator == "":
            self.sep_pattern = re.compile(r"^$")
        else:
            self.sep_pattern = re.compile(r"^" + re.escape(self.separator) + r"(\d*)$")

        self.notes = []
        self.get_notes(note_stream)
        self.safe_mode = True
        self.cleaner = get_cleaner(
            PERMITTED_TAGS, PERMITTED_ATTRIBUTES, PERMITTED_STYLES
        )

    def get_notes(self, note_stream):
        """
        Parse the note stream and obtain the text to be rendered.

        :param note_stream: iterable containing notes by line
        """
        split_notes = []
        split = []
        current_index = 0
        for line in note_stream:
            line = line.rstrip()  # remove newlines
            if line.startswith("[") and line.endswith("]"):
                continue  # Ignore comment lines

            match = self.sep_pattern.match(line)
            if match is not None:
                # If the split is empty and the separator is blank
                # Ignore the break
                if not (split or self.separator):
                    continue

                # Split segment on separator
                notes_splitlength = 1
                if len(match.groups()) == 1 and len(match.group(1)) > 0:
                    notes_splitlength = max(1,int(match.group(1)))
                
                split_notes.append((current_index, current_index + notes_splitlength - 1, "\n".join(split)))
                current_index += notes_splitlength
                split = []
            else:
                split.append(line)
        else:
            split_notes.append((current_index, current_index, "\n".join(split)))

        self.notes = split_notes

    @classmethod
    def from_file(cls, path, separator="", splits_prev=0, splits_next=2):
        """
        Helper method to parse a set of notes read from a given file path.

        :param path: path to notes text file
        :param separator: The separator between split segments (default blank line)
        :return: Instance of Notes parsed from the provided file
        """
        path = Path(path)
        if path.suffix == ".txt":
            preprocessor = TextProcessor()
        elif path.suffix == ".md":
            preprocessor = MarkdownProcessor()
        else:
            preprocessor = None

        with open(path, "r", encoding="utf-8") as f:
            notes = Notes(f, separator, splits_prev, splits_next, preprocessor=preprocessor)
        return notes

    def render_splits(self, main_index):
        """
        Render the notes as a list of text items for HTML

        :param main_index: Split index to rendering
        :return: notes
        """
        note_index = len(self.notes) - 1
        for note_index_loop in range(len(self.notes)):
            if main_index >= self.notes[note_index_loop][0] and main_index <= self.notes[note_index_loop][1]:
                note_index = note_index_loop
                break

        start = note_index - self.splits_prev
        start = max(start, 0)
        end = note_index + self.splits_next + 1
        end = min(end, len(self.notes))
        start = min(start, len(self.notes) - 1)

        result = []

        for idx in range(start, end):
            if idx == 0 or idx < len(self.notes)-1:
                raw_split = self.notes[idx][2]
                if self.preprocessor:
                    split = self.preprocessor.process(raw_split)
                else:
                    split = raw_split
                if idx == note_index:
                    ls_splits_remaining = self.notes[note_index][1] - main_index + 1
                    if (self.notes[note_index][1] - self.notes[note_index][0]) > 0:
                        split+="\n<br/><small>(Remaining splits: " + str(ls_splits_remaining) + ")</small>"
            else:
                split = "<h1>End of Splits</h1>"
            result.append(split)

        # If in safe mode clean the HTML of unsafe data
        if self.safe_mode:
            result = [self.cleaner.clean(html) for html in result]

        return result


def get_cleaner(extra_tags, extra_attributes, extra_styles):
    """
    Get a HTML cleaner to remove dangerous tags

    This handles the external 'bleach' library.
    :param extra_tags:
    :param extra_attributes:
    :param extra_styles:
    :return:
    """
    valid_tags = set(bleach.sanitizer.ALLOWED_TAGS)
    valid_tags.update(extra_tags)
    valid_attributes = bleach.sanitizer.ALLOWED_ATTRIBUTES.copy()
    valid_attributes.update(extra_attributes)

    # Bleach 5.0 changed how CSS works, to avoid changing internals we'll wrap around this
    valid_styles = set(bleach.css_sanitizer.ALLOWED_CSS_PROPERTIES)
    valid_styles.update(extra_styles)
    css_sanitizer = bleach.css_sanitizer.CSSSanitizer(allowed_css_properties=valid_tags)

    cleaner = bleach.sanitizer.Cleaner(
        tags=valid_tags, attributes=valid_attributes, css_sanitizer=css_sanitizer
    )
    return cleaner


class TextProcessor:
    def __init__(self, *, continue_char="\\"):
        """
        Create a basic text processor

        :param continue_char: Character used to indicate a <br> tag should not be added
        """
        self.continue_char = continue_char

    def process(self, raw_text):
        """
        Basic processing for raw text, add breaks for newlines.
        Don't add a break if the line ends with the continuation char but remove the char

        :param raw_text: Basic split text
        :return: Text with <br> inserted for new lines
        """
        split_parts = (
            item[:-1] if item.endswith(self.continue_char) else f"{item}<br>"
            for item in raw_text.split("\n")
        )

        return "\n".join(split_parts)


class MarkdownProcessor:
    default_extensions = ["nl2br", "sane_lists", "tables"]

    def __init__(self, *, extensions=None):
        """
        Create a markdown processor using the markdown extension
        By default this uses the extensions for sane lists, tables and new line to break

        :param extensions: List of specific extensions, if not defined use defailts
        """
        self.extensions = (
            extensions if extensions is not None else self.default_extensions
        )

        self.formatter = markdown.Markdown(extensions=self.extensions)

    def process(self, raw_text):
        """
        Convert the raw MarkDown input into HTML
        :param raw_text: Markdown input as a string
        :return: processed HTML as a string
        """
        processed_text = self.formatter.convert(raw_text)
        self.formatter.reset()
        return processed_text
