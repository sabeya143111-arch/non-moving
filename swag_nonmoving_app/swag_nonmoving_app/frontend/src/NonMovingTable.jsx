
import React, { useEffect, useState } from "react";
import axios from "axios";

export default function NonMovingTable() {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    axios
      .get("https://your-backend-url/api/non_moving")
      .then((res) => {
        setRows(res.data.non_moving || []);
      })
      .catch((err) => {
        console.error(err);
      })
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div>Loading...</div>;

  return (
    <table border="1" cellPadding={4}>
      <thead>
        <tr>
          <th>Branch</th>
          <th>ProductID</th>
          <th>OnHandQty</th>
          <th>Last Sale Date</th>
          <th>Days Since Last Sale</th>
          <th>Total Qty History</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            <td>{r.Branch}</td>
            <td>{r.ProductID}</td>
            <td>{r.OnHandQty}</td>
            <td>{r.LastSaleDate || "-"}</td>
            <td>{r.DaysSinceLastSale}</td>
            <td>{r.TotalQty}</td>
            <td>{r.Status}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
