import { useEffect, useState } from "react";

interface Character {
  name: string;
  voice: string;
}

interface CharacterSelectProps {
  onSelect: (id: string) => void;
}

export function CharacterSelect({ onSelect }: CharacterSelectProps) {
  const [characters, setCharacters] = useState<Record<string, Character>>({});
  const [current, setCurrent] = useState<string | null>(null);

  useEffect(() => {
    fetch("/characters")
      .then((r) => r.json())
      .then((data) => {
        setCharacters(data.characters);
        setCurrent(data.current);
      })
      .catch(() => {});
  }, []);

  const handleChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const id = e.target.value;
    setCurrent(id);
    onSelect(id);
  };

  if (Object.keys(characters).length === 0) return null;

  return (
    <select className="character-select" value={current || ""} onChange={handleChange}>
      {Object.entries(characters).map(([id, char]) => (
        <option key={id} value={id}>
          {char.name}
        </option>
      ))}
    </select>
  );
}
