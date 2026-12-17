from qutepart.indenter.base import IndentAlgBase
import logging

class IndentAlgRust(IndentAlgBase):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.logger = logging.getLogger('qutepart.indenter.ruststyle')
        
    def _computeSmartIndent(self, block, column):
        """Compute smart indent for case when cursor is on (block, column)
        """
        self.logger.debug(f"Processing block '{block.text()}' at column {column}")

        # Ensure bounds check when slicing
        lineStripped = block.text()[:column].strip() if column <= len(block.text()) else block.text().strip()
        spaceLen = len(block.text()) - len(block.text().lstrip())

        if lineStripped and lineStripped[-1] in '}':
            self.logger.debug("Cursor is after a closed brace")
            try:
                foundBlock, foundColumn = self.findBracketBackward(block,
                                                                   min(spaceLen + len(lineStripped) - 1, len(block.text()) - 1),
                                                                   lineStripped[-1])
            except ValueError:
                self.logger.warning("Failed to find matching opening brace")
                pass
            else:
                return self._computeSmartIndent(foundBlock, foundColumn)

        # Indent when a line opens a block with a trailing '{' or a match arm
        # '=>'.
        if lineStripped.endswith('=>') or \
           lineStripped.endswith('{'):
            self.logger.debug("Indenting for match/if/else/loop/for/while/=>/{ statements")
            return self._increaseIndent(self._blockIndent(block))

        # Handle multi-line comments
        if lineStripped.startswith("/*") and not lineStripped.endswith("*/"):
            self.logger.debug("Indenting for multi-line comments (start)")
            return self._increaseIndent(self._blockIndent(block))
        if lineStripped.endswith("*/"):
            # After '*/', return to the indent of the line holding the
            # matching '/*'.
            self.logger.debug("Comment end: aligning with the '/*' opener")
            # If '/*' is on this same line (single-line block comment), keep the
            # current indent.
            if "/*" not in block.text():
                for searchBlock in self.iterateBlocksBackFrom(block.previous()):
                    if "/*" in searchBlock.text():
                        return self._blockIndent(searchBlock)
            return self._blockIndent(block)

        # Un-indenting after the '}' character
        if lineStripped == '}':
            try:
                foundBlock, _ = self.findBracketBackward(block,
                                                         min(spaceLen + len(lineStripped) - 1, len(block.text()) - 1),
                                                         '{')
                self.logger.debug("Un-indenting after '}' character, aligned with '{'")
                return self._blockIndent(foundBlock)
            except ValueError:
                self.logger.warning("Failed to find opening '{', falling back to default un-indenting")
                # If we couldn't find the opening '{', fall back to just decreasing the indentation from the current level.
                return self._decreaseIndent(self._blockIndent(block))

        self.logger.debug("Returning default block indent")
        return self._blockIndent(block)


    def computeSmartIndent(self, block, char):
        block = self._prevNonEmptyBlock(block)
        column = len(block.text())
        return self._computeSmartIndent(block, column)