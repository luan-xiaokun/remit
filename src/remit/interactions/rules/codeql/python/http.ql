import python
import semmle.python.Concepts

from Http::Client::Request r
select r.getLocation().getFile().getRelativePath(),
       r.getLocation().getStartLine(), r.getLocation().getStartColumn(),
       r.getLocation().getEndLine(), r.getLocation().getEndColumn(), r.getFramework()
