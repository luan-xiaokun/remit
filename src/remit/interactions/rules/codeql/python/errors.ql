import python

from SyntaxError e
select e.getFile().getRelativePath(), e.getStartLine(), e.getStartColumn(),
       e.getEndLine(), e.getEndColumn(), "parse-error"
